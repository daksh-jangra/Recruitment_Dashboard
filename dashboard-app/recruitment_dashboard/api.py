"""Signed ingest endpoint for applications from the WordPress plugin.

POST /api/method/recruitment_dashboard.api.ingest (multipart/form-data)

  payload            the plugin's submission.json, byte for byte
  <slot> (files)     one part per file in payload["files"]; field name =
                     slot, filename = stored_name

Reply (inside Frappe's {"message": ...}):
  {"submission_uuid": ..., "reference": "SQF-...", "status": "created"|"duplicate"}

A success reply is only sent after the database commit (frappe.app
application -> sync_database), so the sender may delete its copy when the
reply names the same UUID and reference. See docs/ingest_api.md.
"""

import hashlib
import os
import time

import frappe
from frappe.rate_limiter import rate_limit
from werkzeug.exceptions import TooManyRequests

from recruitment_dashboard.ingest_security import (
    MAX_FILE_BYTES,
    MAX_FILES,
    PROOF_SLOTS,
    IngestConfigurationError,
    IngestRequestError,
    PayloadError,
    RateLimitError,
    UnprocessableError,
    UploadTooLargeError,
    check_same_submission,
    create_or_get_submission,
    inspect_file,
    match_uploads,
    parse_payload,
    verify_signature,
)

INGEST_ROLE = "Recruitment Ingest"
DOCTYPE = "Job Applicant"

# (slot, position within the slot) -> Job Applicant attach field
ATTACH_FIELDS = {
    ("doc_cv", 1): "resume_attachment",
    ("doc_photo", 1): "applicant_photo",
    ("signature", 1): "declaration_signature",
}
for _slot in ("marksheet", "degree", "bedctet", "experience"):
    for _position in (1, 2):
        ATTACH_FIELDS[(f"doc_{_slot}", _position)] = f"doc_{_slot}_{_position}"
# One proof per qualification and job (form 2026-12-03): the field has the slot's name.
for _slot in PROOF_SLOTS:
    ATTACH_FIELDS[(_slot, 1)] = _slot


class IngestHTTPError(Exception):
    def __init__(self, status_code, message):
        self.http_status_code = status_code
        super().__init__(message)


def _positive_env(name, default):
    raw_value = os.environ.get(name, str(default))
    try:
        value = int(raw_value)
    except ValueError:
        raise IngestConfigurationError("bad_configuration") from None
    if value <= 0:
        raise IngestConfigurationError("bad_configuration")
    return value


def _authenticate_request(request, raw_body):
    secret = os.environ.get("RECRUITMENT_INGEST_HMAC_SECRET", "")
    user = os.environ.get("RECRUITMENT_INGEST_USER", "")
    if len(secret.encode("utf-8")) < 32 or not user or user in {"Administrator", "Guest"}:
        raise IngestConfigurationError("ingest_not_configured")

    verify_signature(
        raw_body,
        request.headers.get("X-Recruitment-Timestamp", ""),
        request.headers.get("X-Recruitment-Signature", ""),
        secret.encode("utf-8"),
    )

    if not frappe.db.exists("User", user):
        raise IngestConfigurationError("ingest_user_missing")
    user_doc = frappe.get_doc("User", user)
    assigned_roles = {row.role for row in user_doc.roles}
    if (
        not user_doc.enabled
        or user_doc.user_type != "Website User"
        # Frappe v15 has no "api_access" setting (it is a section heading);
        # an API key is what would give the account API access.
        or user_doc.api_key
        or assigned_roles != {INGEST_ROLE}
    ):
        raise IngestConfigurationError("ingest_user_not_least_privileged")

    frappe.set_user(user)
    if not frappe.has_permission(DOCTYPE, "create"):
        raise IngestConfigurationError("ingest_user_cannot_create")
    if not frappe.has_permission("File", "create"):
        raise IngestConfigurationError("ingest_user_cannot_attach")
    for permission in (
        "read", "write", "delete", "submit", "cancel", "amend", "select",
        "report", "import", "export", "print", "email", "share",
    ):
        # Without a document, owner-only write is not granted here.
        if frappe.has_permission(DOCTYPE, permission):
            raise IngestConfigurationError("ingest_user_has_excess_rights")


def _enforce_applicant_ip_rate_limit(submitted_ip):
    limit = _positive_env("RECRUITMENT_INGEST_RATE_LIMIT", 10)
    window = _positive_env("RECRUITMENT_INGEST_RATE_WINDOW", 60)
    window_number = int(time.time()) // window
    ip_hash = hashlib.sha256(submitted_ip.encode("ascii")).hexdigest()
    key = frappe.cache.make_key(f"recruitment-ingest:{ip_hash}:{window_number}")

    frappe.cache.set(key, 0, ex=window, nx=True)
    if frappe.cache.incrby(key, 1) > limit:
        raise RateLimitError("rate_limited")


def _read_uploads(request):
    if set(request.form.keys()) != {"payload"} or len(request.form.getlist("payload")) != 1:
        raise PayloadError("unexpected:form_field")
    uploads = []
    for field in request.files.keys():
        for upload in request.files.getlist(field):
            if len(uploads) >= MAX_FILES:
                raise PayloadError("unexpected:upload")
            content = upload.stream.read(MAX_FILE_BYTES + 1)
            uploads.append((field, upload.filename or "", content))
    return uploads


def _find_existing(payload):
    """The stored record for this UUID or reference, if any.

    Reads straight from the database: the ingest user has no read right.
    """
    fields = ["name", "submission_uuid", "reference_number"]
    found = []
    by_uuid = frappe.db.get_value(
        DOCTYPE, {"submission_uuid": payload["submission_uuid"]}, fields, as_dict=True
    )
    if by_uuid:
        found.append(by_uuid)
    by_reference = frappe.db.get_value(DOCTYPE, payload["reference"], fields, as_dict=True)
    if by_reference:
        found.append(by_reference)
    if not found:
        return None
    for row in found:
        check_same_submission(
            {"submission_uuid": row.submission_uuid, "reference": row.reference_number},
            payload,
        )
    return {"submission_uuid": payload["submission_uuid"], "reference": payload["reference"]}


def _check_job_opening(job_id):
    job = frappe.db.get_value("Job Opening", job_id, ["name", "status"], as_dict=True)
    if not job:
        raise UnprocessableError("job_opening_missing")
    if job.status == "Closed":
        # HRMS refuses applicants for closed openings (JobApplicant.before_insert).
        raise UnprocessableError("job_opening_closed")


# A rejected applicant may apply again for the same post after this long
# (decision 2026-12-03, checkpoint 6).
REAPPLY_AFTER_MONTHS = 6


def _earlier_application(payload):
    """An earlier application from this email for this post that blocks a new
    one: any, unless it was rejected REAPPLY_AFTER_MONTHS or more ago.

    The Job Opening row is locked first, so two applications for the same post
    arriving at the same moment are checked one after the other.
    Reads straight from the database: the ingest user has no read right.
    """
    from frappe.utils import add_months, get_datetime, now_datetime

    job_id = payload["job"]["id"]
    frappe.db.sql("select name from `tabJob Opening` where name = %(job)s for update", {"job": job_id})
    rows = frappe.db.sql(
        """select name, reference_number, coalesce(nullif(hr_stage, ''), 'New') as stage,
                  coalesce(hr_stage_since, received_at, creation) as since
           from `tabJob Applicant`
           where job_title = %(job)s and lower(email_id) = lower(%(email)s)
             and left(reference_number, 4) = 'SQF-'
           order by creation""",
        {"job": job_id, "email": payload["email"].strip()},
        as_dict=True,
    )
    cutoff = add_months(now_datetime(), -REAPPLY_AFTER_MONTHS)
    for row in rows:
        if not (row.stage == "Rejected" and get_datetime(row.since) <= cutoff):
            return row
    return None


def _applied_again(earlier, payload):
    """Keep the first application: note the attempt in its history and email the
    applicant their earlier reference (once per submission, even if resent)."""
    from frappe.utils import now_datetime

    from recruitment_dashboard.hiring import notify

    marker = "submission " + payload["submission_uuid"]
    if frappe.db.exists("Hiring Event", {"applicant": earlier.name, "event": "Applied again", "reason": marker}):
        return
    frappe.get_doc({
        "doctype": "Hiring Event",
        "applicant": earlier.name,
        "event": "Applied again",
        "detail": f"New application on {now_datetime().strftime('%d %b %Y')} for the same post (not kept)",
        # Not shown on screen; lets a resent copy of the same submission be recognised.
        "reason": marker,
        "user": frappe.session.user,
    }).insert(ignore_permissions=True)
    notify.send(earlier.name, "already_applied")


def _local_datetime(utc_datetime):
    from frappe.utils.data import convert_utc_to_system_timezone

    return convert_utc_to_system_timezone(utc_datetime).replace(tzinfo=None)


def _create_applicant(payload):
    address = payload["address"]
    employment = payload["employment"]
    declaration = payload["declaration"]
    applicant = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "applicant_name": payload["full_name"],
            "email_id": payload["email"],
            "phone_number": payload["mobile"],
            "job_title": payload["job"]["id"],
            "status": "Open",
            "date_of_birth": payload["date_of_birth"],
            "father_husband_name": payload["father_husband_name"],
            "address_line1": address["line1"],
            "address_line2": address["line2"],
            "city": address["city"],
            "state": address["state"],
            "pin_code": address["pin"],
            "qualifications": [
                {
                    "level": row["level"],
                    "qualification": row["qualification"],
                    "board_institute_university": row["board_institute_university"],
                    "passing_year": row["passing_year"],
                    "percentage_grade": row["percentage_grade"],
                    "subjects": row["subjects"],
                }
                for row in payload["qualifications"]
            ],
            "is_fresher": int(payload["fresher"]),
            "total_experience_months": payload["total_experience_months"],
            "experiences": [
                {
                    "designation": row["designation"],
                    "organization": row["organisation"],
                    "post_held": row["post_held"],
                    "from_month": row["from"],
                    "to_month": row["to"],
                    "current": int(row["current"]),
                    "total_months": row["total_months"],
                    "total": row["total"],
                }
                for row in payload["experience"]
            ],
            "current_ctc_lpa": employment["current_ctc_lpa"],
            "expected_ctc_lpa": employment["expected_ctc_lpa"],
            "notice_period": employment["notice_period"],
            "declaration_text_version": declaration["version"],
            "declaration_text": declaration["text"],
            "declaration_accepted": 1,
            "declaration_typed_name": declaration["typed_name"],
            "talent_pool_consent": int(payload["talent_pool_consent"]),
            "submission_uuid": payload["submission_uuid"],
            "reference_number": payload["reference"],
            "form_version": payload["form_version"],
            "job_category": payload["job"]["category"],
            "submitted_at": _local_datetime(payload["submitted_at"]),
            "received_at": frappe.utils.now_datetime(),
            "submitted_ip": payload["submitted_ip"],
        }
    )
    # The record is named by the plugin's reference, not HRMS's default
    # (the email address), so names carry no personal data and match the
    # number the applicant was shown.
    applicant.insert(set_name=payload["reference"])
    if not frappe.has_permission(DOCTYPE, "write", doc=applicant):
        raise IngestConfigurationError("ingest_user_cannot_attach")
    return applicant


def _save_files(applicant, files, written):
    """Stores each file privately, attached to its field. Every File created
    is appended to `written` before it is inserted, for clean-up."""
    values = {}
    frappe.flags.recruitment_ingest_saving_file = True
    try:
        for entry in files:
            field = ATTACH_FIELDS[(entry["slot"], entry["position"])]
            extension = "jpg" if entry["mime"] == "image/jpeg" else entry["stored_name"].rsplit(".", 1)[1]
            file_doc = frappe.get_doc(
                {
                    "doctype": "File",
                    "file_name": f"{applicant.name}-{field}.{extension}",
                    "content": entry["content"],
                    "is_private": 1,
                    "attached_to_doctype": DOCTYPE,
                    "attached_to_name": applicant.name,
                    "attached_to_field": field,
                }
            )
            written.append(file_doc)
            file_doc.insert()
            values[field] = file_doc.file_url
    finally:
        frappe.flags.pop("recruitment_ingest_saving_file", None)
    frappe.db.set_value(DOCTYPE, applicant.name, values, update_modified=False)


def _remove_written_files(written):
    """Backstop after a rollback: delete files this request wrote that no
    committed File record uses. Frappe's own rollback hook covers most
    cases; this also covers a write that failed before its hook was set."""
    for file_doc in written:
        url = file_doc.get("file_url") or ""
        if not url.startswith("/private/files/"):
            continue
        if frappe.db.exists("File", {"file_url": url}):
            continue  # Shared with an existing record (same content).
        path = frappe.get_site_path("private", "files", os.path.basename(url))
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _ingest(request):
    if request.method != "POST":
        raise IngestRequestError("post_required")
    if request.mimetype != "multipart/form-data":
        raise PayloadError("unexpected:content_type")

    max_request_bytes = _positive_env("RECRUITMENT_MAX_REQUEST_BYTES", 45 * 1024 * 1024)
    raw_body = request.get_data(cache=True)
    if len(raw_body) > max_request_bytes:
        raise UploadTooLargeError("too_large:request")

    _authenticate_request(request, raw_body)
    payload = parse_payload(request.form.get("payload"))

    existing = _find_existing(payload)
    if existing:
        return {**existing, "status": "duplicate"}

    _enforce_applicant_ip_rate_limit(payload["submitted_ip"])

    # Every check runs before anything is written.
    files = match_uploads(payload["files"], _read_uploads(request))
    from frappe.core.api.file import get_max_file_size

    max_file_size = get_max_file_size()
    for entry in files:
        if entry["size"] > max_file_size:
            raise UploadTooLargeError("too_large:" + entry["slot"])
        inspect_file(entry)
    if not frappe.utils.validate_email_address(payload["email"]):
        raise PayloadError("invalid:email")
    _check_job_opening(payload["job"]["id"])

    # One application per person per post (checkpoint 6). The second one is not
    # stored; the reply is "duplicate" with the reference the form gave, so the
    # website treats it as delivered and keeps no copy (no plugin change).
    earlier = _earlier_application(payload)
    if earlier:
        _applied_again(earlier, payload)
        return {"submission_uuid": payload["submission_uuid"], "reference": payload["reference"],
                "status": "duplicate"}

    written = []

    def rollback():
        frappe.db.rollback()
        _remove_written_files(written)

    def create():
        applicant = _create_applicant(payload)
        _save_files(applicant, files, written)
        # Virus scan and the application record run in a background job that
        # starts only after this request commits (hiring/documents.py).
        from recruitment_dashboard.hiring.documents import queue_applicant

        queue_applicant(applicant.name)
        # "Application received" (checkpoint 6): queued in this transaction, so
        # it is dropped with everything else if saving fails.
        from recruitment_dashboard.hiring import notify

        notify.send(applicant.name, "received")
        return {"submission_uuid": payload["submission_uuid"], "reference": applicant.name}

    try:
        record, created = create_or_get_submission(
            lambda: _find_existing(payload),
            create,
            (frappe.DuplicateEntryError, frappe.UniqueValidationError),
            rollback,
        )
    except BaseException:
        rollback()
        raise
    return {**record, "status": "created" if created else "duplicate"}


def _discard_messages():
    # Frappe puts msgprint text (which can quote field values) in replies.
    frappe.clear_messages()
    frappe.local.message_log = []


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60, methods=["POST"])
def ingest():
    # Frappe writes the request's form data to logs/frappe.log for any
    # 5xx error (frappe.app.log_error_snapshot). The payload is read from
    # the request itself, so drop the parsed copy first.
    frappe.local.form_dict = frappe._dict()
    try:
        return _ingest(frappe.local.request)
    except RateLimitError as error:
        _discard_messages()
        raise TooManyRequests(description=str(error)) from None
    except IngestRequestError as error:
        _discard_messages()
        raise IngestHTTPError(error.status_code, str(error)) from None
    except Exception as error:
        frappe.db.rollback()
        _discard_messages()
        # The exception text may quote applicant data; log its type only.
        frappe.log_error(
            title="Recruitment ingest: internal error",
            message=f"error_type={type(error).__name__}",
        )
        raise IngestHTTPError(500, "internal_error") from None
