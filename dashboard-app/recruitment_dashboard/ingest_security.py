import hashlib
import hmac
import ipaddress
import json
import re
import time
import uuid
from datetime import date
from pathlib import PurePosixPath


MAX_CHILD_ROWS = 50
MAX_FUTURE_SKEW_SECONDS = 60
MAX_SIGNATURE_AGE_SECONDS = 300


class IngestRequestError(Exception):
    status_code = 400


class AuthenticationError(IngestRequestError):
    status_code = 401


class PayloadError(IngestRequestError):
    status_code = 400


class UploadTooLargeError(IngestRequestError):
    status_code = 413


class UnsupportedFileError(IngestRequestError):
    status_code = 415


class RateLimitError(IngestRequestError):
    status_code = 429


class IngestConfigurationError(IngestRequestError):
    status_code = 503


def verify_signature(raw_body, timestamp, signature, secret, now=None):
    if not isinstance(raw_body, bytes) or not isinstance(secret, bytes) or len(secret) < 32:
        raise IngestConfigurationError("Ingest signing configuration is invalid.")

    if not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{10}", timestamp):
        raise AuthenticationError("Invalid request authentication.")

    if not isinstance(signature, str) or not re.fullmatch(r"[A-Fa-f0-9]{64}", signature):
        raise AuthenticationError("Invalid request authentication.")

    timestamp_seconds = int(timestamp)
    current_time = int(time.time()) if now is None else int(now)
    if (
        timestamp_seconds < current_time - MAX_SIGNATURE_AGE_SECONDS
        or timestamp_seconds > current_time + MAX_FUTURE_SKEW_SECONDS
    ):
        raise AuthenticationError("Request timestamp is outside the permitted window.")

    signed_bytes = timestamp.encode("ascii") + b"." + raw_body
    expected_signature = hmac.new(secret, signed_bytes, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_signature, signature.lower()):
        raise AuthenticationError("Invalid request authentication.")

    return True


def _object_with_exact_keys(value, expected_keys, label):
    if not isinstance(value, dict) or set(value) != set(expected_keys):
        raise PayloadError("Invalid " + label + " fields.")
    return value


def _text(value, label, maximum, required=True):
    if not isinstance(value, str):
        raise PayloadError("Invalid " + label + ".")

    value = value.strip()
    if (required and not value) or len(value) > maximum:
        raise PayloadError("Invalid " + label + ".")
    return value


def _date(value, label, required=True):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise PayloadError("Invalid " + label + ".")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise PayloadError("Invalid " + label + ".") from None
    if parsed.isoformat() != value:
        raise PayloadError("Invalid " + label + ".")
    return value


def validate_payload(payload, today=None):
    payload = _object_with_exact_keys(
        payload,
        {
            "submission_uuid",
            "candidate",
            "qualifications",
            "experiences",
            "declaration",
            "source_job_opening",
            "submitted_ip",
        },
        "submission",
    )

    submission_uuid = payload["submission_uuid"]
    if not isinstance(submission_uuid, str):
        raise PayloadError("Invalid submission UUID.")
    try:
        canonical_uuid = str(uuid.UUID(submission_uuid))
    except (ValueError, AttributeError):
        raise PayloadError("Invalid submission UUID.") from None
    if canonical_uuid != submission_uuid.lower():
        raise PayloadError("Invalid submission UUID.")

    candidate = _object_with_exact_keys(
        payload["candidate"],
        {
            "name",
            "date_of_birth",
            "father_husband_name",
            "mobile",
            "email",
            "address",
        },
        "candidate",
    )
    candidate_name = _text(candidate["name"], "candidate name", 140)
    date_of_birth = _date(candidate["date_of_birth"], "date of birth")
    today = date.today() if today is None else today
    if date.fromisoformat(date_of_birth) >= today:
        raise PayloadError("Invalid date of birth.")

    father_husband_name = _text(
        candidate["father_husband_name"], "father or husband name", 140
    )
    mobile = _text(candidate["mobile"], "mobile number", 32)
    if not re.fullmatch(r"\+?[0-9][0-9 ()-]{5,30}", mobile):
        raise PayloadError("Invalid mobile number.")

    email = _text(candidate["email"], "email", 254)
    if not re.fullmatch(r"[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+", email):
        raise PayloadError("Invalid email.")

    address = _text(candidate["address"], "address", 2000)

    qualifications = payload["qualifications"]
    if (
        not isinstance(qualifications, list)
        or not qualifications
        or len(qualifications) > MAX_CHILD_ROWS
    ):
        raise PayloadError("Invalid qualifications.")

    validated_qualifications = []
    qualification_keys = {
        "qualification",
        "board_institute_university",
        "passing_year",
        "percentage_grade",
        "subjects",
    }
    current_year = today.year
    for row in qualifications:
        row = _object_with_exact_keys(row, qualification_keys, "qualification")
        passing_year = row["passing_year"]
        if (
            type(passing_year) is not int
            or passing_year < 1900
            or passing_year > current_year + 1
        ):
            raise PayloadError("Invalid qualification passing year.")
        validated_qualifications.append(
            {
                "qualification": _text(row["qualification"], "qualification", 140),
                "board_institute_university": _text(
                    row["board_institute_university"],
                    "board, institute, or university",
                    140,
                ),
                "passing_year": passing_year,
                "percentage_grade": _text(
                    row["percentage_grade"], "percentage or grade", 32
                ),
                "subjects": _text(row["subjects"], "subjects", 2000, required=False),
            }
        )

    experiences = payload["experiences"]
    if not isinstance(experiences, list) or len(experiences) > MAX_CHILD_ROWS:
        raise PayloadError("Invalid experience records.")

    validated_experiences = []
    experience_keys = {
        "designation",
        "organization",
        "post_held",
        "from_date",
        "to_date",
        "total",
    }
    for row in experiences:
        row = _object_with_exact_keys(row, experience_keys, "experience")
        from_date = _date(row["from_date"], "experience start date")
        to_date = _date(row["to_date"], "experience end date", required=False)
        if to_date and date.fromisoformat(to_date) < date.fromisoformat(from_date):
            raise PayloadError("Invalid experience date range.")
        validated_experiences.append(
            {
                "designation": _text(row["designation"], "designation", 140),
                "organization": _text(row["organization"], "organization", 140),
                "post_held": _text(row["post_held"], "post held", 140),
                "from_date": from_date,
                "to_date": to_date,
                "total": _text(row["total"], "total experience", 80, required=False),
            }
        )

    declaration = _object_with_exact_keys(
        payload["declaration"],
        {"text", "text_version", "accepted", "typed_name"},
        "declaration",
    )
    declaration_text = _text(declaration["text"], "declaration text", 4000)
    text_version = _text(declaration["text_version"], "declaration version", 40)
    if declaration["accepted"] is not True:
        raise PayloadError("Declaration must be accepted.")
    typed_name = _text(declaration["typed_name"], "declaration name", 140)
    if " ".join(typed_name.casefold().split()) != " ".join(
        candidate_name.casefold().split()
    ):
        raise PayloadError("Declaration name must match the candidate name.")

    source_job_opening = _text(
        payload["source_job_opening"], "source Job Opening", 140
    )
    submitted_ip = _text(payload["submitted_ip"], "submitted IP", 45)
    try:
        submitted_ip = str(ipaddress.ip_address(submitted_ip))
    except ValueError:
        raise PayloadError("Invalid submitted IP.") from None

    return {
        "submission_uuid": canonical_uuid,
        "candidate": {
            "name": candidate_name,
            "date_of_birth": date_of_birth,
            "father_husband_name": father_husband_name,
            "mobile": mobile,
            "email": email,
            "address": address,
        },
        "qualifications": validated_qualifications,
        "experiences": validated_experiences,
        "declaration": {
            "text": declaration_text,
            "text_version": text_version,
            "accepted": True,
            "typed_name": typed_name,
        },
        "source_job_opening": source_job_opening,
        "submitted_ip": submitted_ip,
    }


def validate_upload(filename, content, max_bytes, is_signature=False, mime_detector=None):
    if not isinstance(content, bytes) or not content:
        raise UnsupportedFileError("Uploaded file is empty or invalid.")
    if len(content) > max_bytes:
        raise UploadTooLargeError("A file exceeds the configured per-file size limit.")

    safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    extension = PurePosixPath(safe_filename).suffix.lower()
    if mime_detector is None:
        try:
            import magic
        except ImportError:
            raise IngestConfigurationError("The server MIME detector is unavailable.") from None
        mime_detector = magic.from_buffer

    try:
        detected_mime = mime_detector(content, mime=True)
    except OSError:
        raise IngestConfigurationError("The server MIME detector is unavailable.") from None

    allowed_extensions = {
        "application/pdf": {".pdf"},
        "image/jpeg": {".jpg", ".jpeg"},
        "image/png": {".png"},
    }
    if (
        detected_mime not in allowed_extensions
        or extension not in allowed_extensions[detected_mime]
        or (is_signature and detected_mime not in {"image/jpeg", "image/png"})
    ):
        raise UnsupportedFileError("Uploaded file type is not allowed.")

    return {
        "content": content,
        "extension": ".jpg" if detected_mime == "image/jpeg" else extension,
        "mime_type": detected_mime,
    }


def create_or_get_submission(submission_uuid, lookup, create, duplicate_error):
    existing = lookup(submission_uuid)
    if existing:
        return existing, False

    try:
        return create(), True
    except duplicate_error:
        existing = lookup(submission_uuid)
        if existing:
            return existing, False
        raise


def parse_payload(payload_text):
    if not isinstance(payload_text, str):
        raise PayloadError("A JSON payload is required.")
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        raise PayloadError("Invalid JSON payload.") from None
    return validate_payload(payload)
