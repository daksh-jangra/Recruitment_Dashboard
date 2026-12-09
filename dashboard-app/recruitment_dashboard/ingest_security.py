"""Checks for signed application deliveries from the WordPress plugin.

Pure Python (no Frappe imports) so it can be unit-tested offline. The
contract is the plugin's outbox record, schema "sqf-outbox-v1"
(docs/ingest_api.md). Everything is an allowlist: unknown keys, wrong types,
over-long text and unexpected files are refused.

Error messages are short codes such as "invalid:address.city". They name
fields, never values, so they are safe to log and to send back.
"""

import hashlib
import hmac
import ipaddress
import json
import re
import time
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from io import BytesIO

SCHEMA = "sqf-outbox-v1"

MAX_FUTURE_SKEW_SECONDS = 60
MAX_SIGNATURE_AGE_SECONDS = 300
MAX_PAYLOAD_BYTES = 512 * 1024

# Same limits as the plugin (SQF_Config).
MAX_FILE_BYTES = 5_000_000
# Raised with the proof uploads (form 2026-12-03): CV, photo, signature, up to
# 11 qualification proofs and 10 job proofs = 24 files.
MAX_TOTAL_BYTES = 40_000_000
MAX_FILES = 25
MAX_IMAGE_PIXELS = 40_000_000
MAX_ADDITIONAL_QUALIFICATIONS = 5
MAX_EXPERIENCE_ROWS = 10
MAX_CTC_LPA = 1000
IST = timezone(timedelta(hours=5, minutes=30))

PDF = "application/pdf"
JPEG = "image/jpeg"
PNG = "image/png"
EXTENSIONS = {PDF: {"pdf"}, JPEG: {"jpg", "jpeg"}, PNG: {"png"}}

# slot: (minimum files, maximum files, allowed types)
SLOTS = {
    "doc_cv": (1, 1, {PDF}),
    "doc_photo": (1, 1, {JPEG, PNG}),
    "doc_marksheet": (0, 2, {PDF, JPEG, PNG}),
    "doc_degree": (0, 2, {PDF, JPEG, PNG}),
    "doc_bedctet": (0, 2, {PDF, JPEG, PNG}),
    "doc_experience": (0, 2, {PDF, JPEG, PNG}),
    "signature": (1, 1, {JPEG, PNG}),
}
# Removed from the form on 2026-12-03 (replaced by one proof per row); still
# accepted from the earlier form so nothing already saved is lost.
LEGACY_SLOTS = ("doc_marksheet", "doc_degree", "doc_bedctet", "doc_experience")
LEGACY_FORM_VERSIONS = frozenset({"form-spec-2026-12-01"})

MAX_ADDITIONAL_PROOFS = 5
MAX_EXPERIENCE_PROOFS = 10

CATEGORIES = {"academic", "sports", "operations", "technology"}
BED_CTET = {"required", "optional", "hidden"}
NOTICE_PERIODS = (
    "Immediate", "15 days", "30 days", "60 days", "90 days", "More than 90 days",
)
FIXED_QUALIFICATIONS = {
    "class_x": "Class X",
    "class_xii": "Class XII / Diploma",
    "graduation": None,
    "post_graduation": None,
    "bed": None,
    "ctet": "CTET",
}
QUALIFICATION_LEVELS = set(FIXED_QUALIFICATIONS) | {"additional"}

# One proof under each qualification and job (form 2026-12-03): the mark sheet
# or certificate, and the proof of work (letter, offer, salary slip or ID card).
PROOF_SLOTS = (
    tuple(f"proof_{level}" for level in FIXED_QUALIFICATIONS)
    + tuple(f"proof_additional_{n}" for n in range(1, MAX_ADDITIONAL_PROOFS + 1))
    + tuple(f"proof_experience_{n}" for n in range(1, MAX_EXPERIENCE_PROOFS + 1))
)
for _slot in PROOF_SLOTS:
    SLOTS[_slot] = (0, 1, {PDF, JPEG, PNG})


class IngestRequestError(Exception):
    status_code = 400


class AuthenticationError(IngestRequestError):
    status_code = 401


class PayloadError(IngestRequestError):
    status_code = 400


class ConflictError(IngestRequestError):
    status_code = 409


class UploadTooLargeError(IngestRequestError):
    status_code = 413


class UnsupportedFileError(IngestRequestError):
    status_code = 415


class UnprocessableError(IngestRequestError):
    """Valid request that this dashboard cannot accept as it stands
    (for example the Job Opening is missing or closed)."""

    status_code = 422


class RateLimitError(IngestRequestError):
    status_code = 429


class IngestConfigurationError(IngestRequestError):
    status_code = 503


# ---------------------------------------------------------------------------
# Request signature
# ---------------------------------------------------------------------------


def verify_signature(raw_body, timestamp, signature, secret, now=None):
    if not isinstance(raw_body, bytes) or not isinstance(secret, bytes) or len(secret) < 32:
        raise IngestConfigurationError("signing_not_configured")

    if not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{10}", timestamp):
        raise AuthenticationError("bad_signature")

    if not isinstance(signature, str) or not re.fullmatch(r"[A-Fa-f0-9]{64}", signature):
        raise AuthenticationError("bad_signature")

    timestamp_seconds = int(timestamp)
    current_time = int(time.time()) if now is None else int(now)
    if (
        timestamp_seconds < current_time - MAX_SIGNATURE_AGE_SECONDS
        or timestamp_seconds > current_time + MAX_FUTURE_SKEW_SECONDS
    ):
        raise AuthenticationError("stale_timestamp")

    signed_bytes = timestamp.encode("ascii") + b"." + raw_body
    expected_signature = hmac.new(secret, signed_bytes, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_signature, signature.lower()):
        raise AuthenticationError("bad_signature")

    return True


# ---------------------------------------------------------------------------
# Field helpers
# ---------------------------------------------------------------------------


def _invalid(path):
    return PayloadError("invalid:" + path)


def _exact_keys(value, keys, path):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise _invalid(path)
    return value


def _safe(value, multiline):
    # Same rule as the plugin (SQF_Validator::safe_text): no control
    # characters (multiline text may contain line breaks) and no < or >.
    allowed = {"\n", "\r"} if multiline else set()
    for char in value:
        if (ord(char) < 0x20 or ord(char) == 0x7F) and char not in allowed:
            return False
    return "<" not in value and ">" not in value


def _text(value, path, minimum, maximum, multiline=False):
    if not isinstance(value, str) or not _safe(value, multiline):
        raise _invalid(path)
    if not multiline and value != " ".join(value.split()):
        raise _invalid(path)  # The plugin stores single-line text collapsed.
    if multiline and value != value.strip():
        raise _invalid(path)
    if not minimum <= len(value) <= maximum:
        raise _invalid(path)
    return value


def _person_name(value, path):
    value = _text(value, path, 2, 140)
    if unicodedata.category(value[0])[0] not in "LM":
        raise _invalid(path)
    for char in value:
        if char not in " .'-" and unicodedata.category(char)[0] not in "LM":
            raise _invalid(path)
    return value


def _boolean(value, path):
    if not isinstance(value, bool):
        raise _invalid(path)
    return value


def _integer(value, path, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise _invalid(path)
    return value


def _choice(value, path, choices):
    if not isinstance(value, str) or value not in choices:
        raise _invalid(path)
    return value


def _iso_date(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise _invalid(path)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise _invalid(path) from None


def _month(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise _invalid(path)
    year, month = int(value[:4]), int(value[5:])
    if year < 1950 or not 1 <= month <= 12:
        raise _invalid(path)
    return year, month


def _lpa(value, path):
    if type(value) not in (int, float) or value != value:  # bool, NaN
        raise _invalid(path)
    if not 0 <= value <= MAX_CTC_LPA or round(value, 2) != value:
        raise _invalid(path)
    return float(value)


def months_inclusive(start, end):
    """Both months count, as in the plugin: Jan-Jan is 1, Jan-Dec is 12."""
    return (end[0] - start[0]) * 12 + (end[1] - start[1]) + 1


def format_months(months):
    """Port of SQF_Validator::format_months."""
    years, rest = divmod(months, 12)
    parts = []
    if years:
        parts.append(f"{years} year" if years == 1 else f"{years} years")
    if rest or not years:
        parts.append(f"{rest} month" if rest == 1 else f"{rest} months")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Payload (submission.json)
# ---------------------------------------------------------------------------

TOP_LEVEL_KEYS = {
    "schema", "form_version", "submission_uuid", "reference", "submitted_at",
    "job", "full_name", "date_of_birth", "father_husband_name", "mobile",
    "email", "address", "qualifications", "fresher", "experience",
    "total_experience_months", "employment", "declaration",
    "talent_pool_consent", "submitted_ip", "files",
}


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PayloadError("invalid:duplicate_key")
        result[key] = value
    return result


def _reject_constant(_name):
    raise PayloadError("invalid:json")


def parse_payload(payload_text, now=None):
    if not isinstance(payload_text, str) or not payload_text:
        raise PayloadError("missing:payload")
    if len(payload_text.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise PayloadError("too_large:payload")
    try:
        payload = json.loads(
            payload_text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, RecursionError):
        raise PayloadError("invalid:json") from None
    return validate_payload(payload, now=now)


def validate_payload(payload, now=None):
    """Validates an sqf-outbox-v1 record and returns a normalised copy."""
    _exact_keys(payload, TOP_LEVEL_KEYS, "submission")
    if payload["schema"] != SCHEMA:
        raise PayloadError("unsupported:schema")

    now = datetime.now(timezone.utc) if now is None else now
    form_version = payload["form_version"]
    if not isinstance(form_version, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", form_version):
        raise _invalid("form_version")

    submission_uuid = payload["submission_uuid"]
    if not isinstance(submission_uuid, str) or not re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", submission_uuid
    ):
        raise _invalid("submission_uuid")
    submission_uuid = str(uuid.UUID(submission_uuid))

    reference = payload["reference"]
    if not isinstance(reference, str) or not re.fullmatch(
        r"SQF-[0-9]{6}-[0-9A-HJKMNP-TV-Z]{6}", reference
    ):
        raise _invalid("reference")

    submitted_raw = payload["submitted_at"]
    if not isinstance(submitted_raw, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", submitted_raw
    ):
        raise _invalid("submitted_at")
    try:
        submitted_at = datetime.strptime(submitted_raw, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        raise _invalid("submitted_at") from None
    if submitted_at > now + timedelta(seconds=MAX_FUTURE_SKEW_SECONDS):
        raise _invalid("submitted_at")
    submitted_ist = submitted_at.astimezone(IST)
    if reference[4:10] != submitted_ist.strftime("%y%m%d"):
        raise _invalid("reference")  # The plugin dates references in IST.

    job = _exact_keys(payload["job"], {"id", "title", "category", "bed_ctet"}, "job")
    if not isinstance(job["id"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,139}", job["id"]):
        raise _invalid("job.id")
    job = {
        "id": job["id"],
        "title": _text(job["title"], "job.title", 1, 140),
        "category": _choice(job["category"], "job.category", CATEGORIES),
        "bed_ctet": _choice(job["bed_ctet"], "job.bed_ctet", BED_CTET),
    }

    full_name = _person_name(payload["full_name"], "full_name")
    date_of_birth = _iso_date(payload["date_of_birth"], "date_of_birth")
    if date_of_birth.year < 1900 or date_of_birth >= submitted_ist.date():
        raise _invalid("date_of_birth")
    # Optional on the form since 2026-12-09: sent as "".
    father_husband_name = payload["father_husband_name"]
    if father_husband_name != "":
        father_husband_name = _person_name(father_husband_name, "father_husband_name")

    mobile = payload["mobile"]
    if not isinstance(mobile, str) or not re.fullmatch(r"\+91[6-9][0-9]{9}", mobile):
        raise _invalid("mobile")

    # 140 characters: the size of HRMS's Job Applicant email field.
    email = payload["email"]
    if (
        not isinstance(email, str)
        or len(email) > 140
        or not re.fullmatch(r"[^@\s<>]{1,64}@[^@\s.<>]+(?:\.[^@\s.<>]+)+", email)
        or not _safe(email, False)
    ):
        raise _invalid("email")

    address = _exact_keys(payload["address"], {"line1", "line2", "city", "state", "pin"}, "address")
    address = {
        "line1": _text(address["line1"], "address.line1", 1, 200),
        "line2": _text(address["line2"], "address.line2", 0, 200),
        "city": _text(address["city"], "address.city", 1, 100),
        "state": _text(address["state"], "address.state", 2, 100),
        "pin": address["pin"],
    }
    if not isinstance(address["pin"], str) or not re.fullmatch(r"[1-9][0-9]{5}", address["pin"]):
        raise _invalid("address.pin")

    qualifications = _qualifications(payload["qualifications"], submitted_ist.year + 1)
    fresher, experiences, total_months = _experience(payload, submitted_ist)
    employment = _employment(payload["employment"])

    declaration = _exact_keys(
        payload["declaration"], {"version", "text", "accepted", "typed_name"}, "declaration"
    )
    declaration = {
        "version": _text(declaration["version"], "declaration.version", 1, 40),
        "text": _text(declaration["text"], "declaration.text", 1, 4000),
        "accepted": declaration["accepted"],
        "typed_name": _text(declaration["typed_name"], "declaration.typed_name", 1, 140),
    }
    if declaration["accepted"] is not True:
        raise _invalid("declaration.accepted")
    if declaration["typed_name"].casefold() != full_name.casefold():
        raise _invalid("declaration.typed_name")

    submitted_ip = payload["submitted_ip"]
    try:
        submitted_ip = str(ipaddress.ip_address(submitted_ip))
    except ValueError:
        raise _invalid("submitted_ip") from None

    return {
        "schema": SCHEMA,
        "form_version": form_version,
        "submission_uuid": submission_uuid,
        "reference": reference,
        "submitted_at": submitted_at,
        "job": job,
        "full_name": full_name,
        "date_of_birth": date_of_birth.isoformat(),
        "father_husband_name": father_husband_name,
        "mobile": mobile,
        "email": email,
        "address": address,
        "qualifications": qualifications,
        "fresher": fresher,
        "experience": experiences,
        "total_experience_months": total_months,
        "employment": employment,
        "declaration": declaration,
        "talent_pool_consent": _boolean(payload["talent_pool_consent"], "talent_pool_consent"),
        "submitted_ip": submitted_ip,
        "files": check_proofs(
            form_version, qualifications, experiences, validate_manifest(payload["files"])
        ),
    }


def expected_proofs(qualifications, experiences):
    """The proof slots the rows sent need: one per qualification and job."""
    slots = []
    additional = 0
    for row in qualifications:
        if row["level"] == "additional":
            additional += 1
            slots.append(f"proof_additional_{additional}")
        else:
            slots.append(f"proof_{row['level']}")
    slots += [f"proof_experience_{n}" for n in range(1, len(experiences) + 1)]
    return slots


def check_proofs(form_version, qualifications, experiences, files):
    """The earlier form sends the old document slots and no proofs; every
    later form sends exactly one proof per qualification and job and none of
    the old slots."""
    present = [entry["slot"] for entry in files if entry["slot"] in PROOF_SLOTS]
    legacy = [entry["slot"] for entry in files if entry["slot"] in LEGACY_SLOTS]
    if form_version in LEGACY_FORM_VERSIONS:
        if present:
            raise _invalid("files.proof")
        return files
    if legacy:
        raise _invalid("files." + legacy[0])
    if sorted(present) != sorted(expected_proofs(qualifications, experiences)):
        raise _invalid("files.proof")
    return files


def _qualifications(rows, max_year):
    if not isinstance(rows, list) or not rows:
        raise _invalid("qualifications")
    keys = {
        "qualification", "board_institute_university", "passing_year",
        "percentage_grade", "subjects", "level",
    }
    seen = set()
    additional = 0
    result = []
    for index, row in enumerate(rows):
        path = f"qualifications.{index}"
        _exact_keys(row, keys, path)
        level = _choice(row["level"], path + ".level", QUALIFICATION_LEVELS)
        if level == "additional":
            additional += 1
        elif level in seen:
            raise _invalid(path + ".level")
        seen.add(level)
        qualification = _text(row["qualification"], path + ".qualification", 1, 140)
        fixed = FIXED_QUALIFICATIONS.get(level)
        if fixed and qualification != fixed:
            raise _invalid(path + ".qualification")
        result.append(
            {
                "level": level,
                "qualification": qualification,
                "board_institute_university": _text(
                    row["board_institute_university"], path + ".board_institute_university", 1, 140
                ),
                "passing_year": _integer(row["passing_year"], path + ".passing_year", 1950, max_year),
                "percentage_grade": _text(row["percentage_grade"], path + ".percentage_grade", 1, 32),
                "subjects": _text(row["subjects"], path + ".subjects", 0, 500, multiline=True),
            }
        )
    if additional > MAX_ADDITIONAL_QUALIFICATIONS or not {"class_x", "class_xii"} <= seen:
        raise _invalid("qualifications")
    return result


def _experience(payload, submitted_ist):
    fresher = _boolean(payload["fresher"], "fresher")
    rows = payload["experience"]
    total = payload["total_experience_months"]
    if not isinstance(rows, list) or len(rows) > MAX_EXPERIENCE_ROWS:
        raise _invalid("experience")
    if fresher and (rows or total != 0):
        raise _invalid("experience")
    if not fresher and not rows:
        raise _invalid("experience")

    keys = {
        "designation", "organisation", "post_held", "from", "to", "current",
        "total_months", "total",
    }
    this_month = (submitted_ist.year, submitted_ist.month)
    result = []
    current_count = 0
    months_sum = 0
    for index, row in enumerate(rows):
        path = f"experience.{index}"
        _exact_keys(row, keys, path)
        current = _boolean(row["current"], path + ".current")
        start = _month(row["from"], path + ".from")
        if current:
            current_count += 1
            if row["to"] is not None:
                raise _invalid(path + ".to")
            end = this_month
        else:
            end = _month(row["to"], path + ".to")
        if end < start or end > this_month:
            raise _invalid(path + ".to")
        months = _integer(row["total_months"], path + ".total_months", 1, 1200)
        if months != months_inclusive(start, end):
            raise _invalid(path + ".total_months")
        if row["total"] != format_months(months):
            raise _invalid(path + ".total")
        months_sum += months
        result.append(
            {
                "designation": _text(row["designation"], path + ".designation", 1, 140),
                "organisation": _text(row["organisation"], path + ".organisation", 1, 140),
                # "Post held" left the form on 2026-12-09; older files still carry it.
                "post_held": _text(row["post_held"], path + ".post_held", 0, 140),
                "from": row["from"],
                "to": row["to"],
                "current": current,
                "total_months": months,
                "total": row["total"],
            }
        )
    if current_count > 1:
        raise _invalid("experience")
    if type(total) is not int or total != months_sum:
        raise _invalid("total_experience_months")
    return fresher, result, total


def _employment(value):
    allowed = {"current_ctc_lpa", "expected_ctc_lpa", "notice_period"}
    if not isinstance(value, dict) or not set(value) <= allowed:
        raise _invalid("employment")
    # Expected CTC left the form on 2026-12-09; older files still carry it.
    result = {"current_ctc_lpa": None, "expected_ctc_lpa": None, "notice_period": None}
    if "expected_ctc_lpa" in value:
        result["expected_ctc_lpa"] = _lpa(value["expected_ctc_lpa"], "employment.expected_ctc_lpa")
    if "current_ctc_lpa" in value:
        result["current_ctc_lpa"] = _lpa(value["current_ctc_lpa"], "employment.current_ctc_lpa")
    if "notice_period" in value:
        result["notice_period"] = _choice(
            value["notice_period"], "employment.notice_period", NOTICE_PERIODS
        )
    return result


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def validate_manifest(files):
    """Checks the payload's files list; returns it with slot positions."""
    if not isinstance(files, list) or not 0 < len(files) <= MAX_FILES:
        raise _invalid("files")
    keys = {"slot", "stored_name", "original_name", "size", "mime", "sha256", "source"}
    counts = {}
    names = set()
    total = 0
    result = []
    for index, entry in enumerate(files):
        path = f"files.{index}"
        _exact_keys(entry, keys, path)
        slot = _choice(entry["slot"], path + ".slot", SLOTS)
        mime = _choice(entry["mime"], path + ".mime", SLOTS[slot][2])
        name = entry["stored_name"]
        match = isinstance(name, str) and re.fullmatch(r"[0-9a-f]{32}\.(pdf|jpg|jpeg|png)", name)
        if not match or match.group(1) not in EXTENSIONS[mime] or name in names:
            raise _invalid(path + ".stored_name")
        names.add(name)
        size = entry["size"]
        if type(size) is not int or size < 1:
            raise _invalid(path + ".size")
        if size > MAX_FILE_BYTES:
            raise UploadTooLargeError("too_large:" + path)
        if not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise _invalid(path + ".sha256")
        source = _choice(entry["source"], path + ".source", {"uploaded", "drawn"})
        if source == "drawn" and slot != "signature":
            raise _invalid(path + ".source")
        # Never stored (it may hold a name). A signature drawn on the form has
        # no file name, so the plugin sends null; uploaded files have one.
        original = entry["original_name"]
        if source == "drawn":
            if original is not None:
                raise _invalid(path + ".original_name")
        elif not isinstance(original, str) or not 0 < len(original) <= 255:
            raise _invalid(path + ".original_name")
        counts[slot] = counts.get(slot, 0) + 1
        total += size
        result.append(
            {
                "slot": slot,
                "position": counts[slot],
                "stored_name": name,
                "size": size,
                "mime": mime,
                "sha256": entry["sha256"],
                "source": source,
            }
        )
    for slot, (minimum, maximum, _types) in SLOTS.items():
        if not minimum <= counts.get(slot, 0) <= maximum:
            raise _invalid("files." + slot)
    if total > MAX_TOTAL_BYTES:
        raise UploadTooLargeError("too_large:files")
    return result


def match_uploads(manifest, uploads):
    """Pairs each manifest entry with exactly one uploaded part.

    uploads: list of (field_name, filename, content bytes). The field name
    must be the slot and the filename the stored name; size and SHA-256 must
    match the manifest.
    """
    by_key = {}
    for field, filename, content in uploads:
        key = (field, filename)
        if key in by_key:
            raise PayloadError("unexpected:upload")
        by_key[key] = content
    if len(by_key) != len(manifest):
        raise PayloadError("unexpected:upload")

    matched = []
    for index, entry in enumerate(manifest):
        content = by_key.get((entry["slot"], entry["stored_name"]))
        if content is None:
            raise PayloadError(f"missing:files.{index}")
        if len(content) > MAX_FILE_BYTES:
            raise UploadTooLargeError(f"too_large:files.{index}")
        if len(content) != entry["size"] or hashlib.sha256(content).hexdigest() != entry["sha256"]:
            raise PayloadError(f"mismatch:files.{index}")
        matched.append({**entry, "content": content})
    return matched


def detect_type(content, entry, mime_detector=None):
    """The stored type must match what the content really is."""
    if mime_detector is None:
        try:
            import magic
        except ImportError:
            raise IngestConfigurationError("mime_detector_unavailable") from None
        mime_detector = magic.from_buffer
    try:
        detected = mime_detector(content, mime=True)
    except OSError:
        raise IngestConfigurationError("mime_detector_unavailable") from None
    if detected != entry["mime"] or detected not in SLOTS[entry["slot"]][2]:
        raise UnsupportedFileError("type:" + entry["slot"])
    return detected


# Names whose presence anywhere in a PDF's object graph means active content.
_PDF_ACTIVE_KEYS = {"/JS", "/JavaScript", "/RichMedia", "/XFA"}
_PDF_ACTIVE_ACTIONS = {"/JavaScript", "/Launch"}
# Raw-byte backstop for files the parser reads differently from a viewer.
# Only the long name: "/JS" occurs by chance in compressed image data.
_PDF_RAW_ACTIVE = re.compile(rb"/JavaScript(?=[\s/<>\[\]()%{}]|$)")
_PDF_MAX_OBJECTS = 100_000


def inspect_pdf(content, slot):
    """Refuses damaged, encrypted or active (JavaScript) PDFs.

    Frappe's own check (frappe.utils.pdf.pdf_contains_js) does not follow
    indirect references, so a script in the document catalog is missed, and
    a damaged file makes it crash. This walks every object reachable from
    the trailer, resolving references (object streams included).
    """
    error = UnsupportedFileError("unsafe_pdf:" + slot)
    if _PDF_RAW_ACTIVE.search(content):
        raise error
    try:
        from pypdf import PdfReader
        from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject
    except ImportError:
        raise IngestConfigurationError("pdf_reader_unavailable") from None

    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise error
        stack = [reader.trailer]
        seen = set()
        visited = 0
        while stack:
            obj = stack.pop()
            if isinstance(obj, IndirectObject):
                key = (obj.idnum, obj.generation)
                if key in seen:
                    continue
                seen.add(key)
                obj = obj.get_object()
            visited += 1
            if visited > _PDF_MAX_OBJECTS:
                raise error
            if isinstance(obj, DictionaryObject):
                for name, value in obj.items():
                    if name in _PDF_ACTIVE_KEYS:
                        raise error
                    if name == "/S" and value in _PDF_ACTIVE_ACTIONS:
                        raise error
                    stack.append(value)
            elif isinstance(obj, ArrayObject):
                stack.extend(obj)
        if len(reader.pages) < 1:
            raise error
    except UnsupportedFileError:
        raise
    except Exception:  # Any parser failure means a damaged or hostile file.
        raise UnsupportedFileError("damaged_pdf:" + slot) from None


def inspect_image(content, mime, slot):
    """Refuses images that do not fully decode or are too large in pixels."""
    try:
        from PIL import Image
    except ImportError:
        raise IngestConfigurationError("image_reader_unavailable") from None
    expected = {JPEG: "JPEG", PNG: "PNG"}[mime]
    try:
        with Image.open(BytesIO(content)) as image:
            width, height = image.size
            if image.format != expected or width < 1 or height < 1:
                raise UnsupportedFileError("type:" + slot)
            if width * height > MAX_IMAGE_PIXELS:
                raise UnsupportedFileError("too_many_pixels:" + slot)
            image.load()
    except UnsupportedFileError:
        raise
    except Exception:
        raise UnsupportedFileError("damaged_image:" + slot) from None


def inspect_file(entry, mime_detector=None):
    detect_type(entry["content"], entry, mime_detector)
    if entry["mime"] == PDF:
        inspect_pdf(entry["content"], entry["slot"])
    else:
        inspect_image(entry["content"], entry["mime"], entry["slot"])


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


def create_or_get_submission(lookup, create, duplicate_errors, rollback):
    """Returns (record, created).

    lookup() finds an existing record for this submission. If create()
    loses a race (unique key violation), the transaction is rolled back and
    the winner's record is returned instead of an error.
    """
    existing = lookup()
    if existing:
        return existing, False
    try:
        return create(), True
    except duplicate_errors:
        rollback()
        existing = lookup()
        if existing:
            return existing, False
        raise ConflictError("conflict:reference") from None


def check_same_submission(existing, payload):
    """A record found by UUID or reference must be this exact submission."""
    if (
        existing["submission_uuid"] != payload["submission_uuid"]
        or existing["reference"] != payload["reference"]
    ):
        raise ConflictError("conflict:submission")
    return existing
