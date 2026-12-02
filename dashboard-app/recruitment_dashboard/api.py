import hashlib
import os
import time
import uuid

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils.file_manager import delete_file, get_content_hash, save_file
from werkzeug.exceptions import TooManyRequests

from recruitment_dashboard.ingest_security import (
    IngestConfigurationError,
    IngestRequestError,
    PayloadError,
    RateLimitError,
    UploadTooLargeError,
    create_or_get_submission,
    parse_payload,
    validate_upload,
    verify_signature,
)


class IngestHTTPError(Exception):
    def __init__(self, status_code, message):
        self.http_status_code = status_code
        super().__init__(message)


def _positive_env(name, default):
    raw_value = os.environ.get(name, str(default))
    try:
        value = int(raw_value)
    except ValueError:
        raise IngestConfigurationError("Ingest configuration is invalid.") from None
    if value <= 0:
        raise IngestConfigurationError("Ingest configuration is invalid.")
    return value


def _authenticate_request(request, raw_body):
    secret = os.environ.get("RECRUITMENT_INGEST_HMAC_SECRET", "")
    user = os.environ.get("RECRUITMENT_INGEST_USER", "")
    if len(secret.encode("utf-8")) < 32 or not user or user in {"Administrator", "Guest"}:
        raise IngestConfigurationError("Ingest authentication is not configured.")

    verify_signature(
        raw_body,
        request.headers.get("X-Recruitment-Timestamp", ""),
        request.headers.get("X-Recruitment-Signature", ""),
        secret.encode("utf-8"),
    )

    user_doc = frappe.get_doc("User", user)
    assigned_roles = {row.role for row in user_doc.roles}
    if (
        not user_doc.enabled
        or user_doc.user_type != "Website User"
        # Frappe v15 has no "api_access" setting (it is a section heading);
        # an API key is what would give the account API access.
        or user_doc.api_key
        or assigned_roles != {"Recruitment Ingest"}
    ):
        raise IngestConfigurationError("The configured ingest user is not least-privileged.")

    frappe.set_user(user)
    if not frappe.has_permission("Job Applicant", "create"):
        raise IngestConfigurationError("The ingest user lacks applicant create permission.")
    if not frappe.has_permission("File", "create"):
        raise IngestConfigurationError("The ingest user lacks attachment permission.")

    for permission in (
        "read",
        "write",
        "delete",
        "submit",
        "cancel",
        "amend",
        "select",
        "report",
        "import",
        "export",
        "print",
        "email",
        "share",
    ):
        if frappe.has_permission("Job Applicant", permission):
            raise IngestConfigurationError("The ingest user has excessive applicant permissions.")


def _enforce_applicant_ip_rate_limit(submitted_ip):
    limit = _positive_env("RECRUITMENT_INGEST_RATE_LIMIT", 10)
    window = _positive_env("RECRUITMENT_INGEST_RATE_WINDOW", 60)
    window_number = int(time.time()) // window
    ip_hash = hashlib.sha256(submitted_ip.encode("ascii")).hexdigest()
    key = frappe.cache.make_key(f"recruitment-ingest:{ip_hash}:{window_number}")

    frappe.cache.set(key, 0, ex=window, nx=True)
    if frappe.cache.incrby(key, 1) > limit:
        raise RateLimitError("Too many submissions. Try again later.")


def _request_files(request, max_file_bytes):
    if set(request.form.keys()) != {"payload"}:
        raise PayloadError("Unexpected multipart fields.")
    if len(request.form.getlist("payload")) != 1:
        raise PayloadError("Exactly one JSON payload is required.")
    if set(request.files.keys()) - {"documents", "signature"}:
        raise PayloadError("Unexpected uploaded file fields.")
    if len(request.files.getlist("documents")) > 20:
        raise PayloadError("Too many uploaded documents.")

    signature_files = request.files.getlist("signature")
    if len(signature_files) != 1:
        raise PayloadError("Exactly one signature image is required.")

    validated_files = []
    for upload in signature_files:
        content = upload.stream.read(max_file_bytes + 1)
        validated_files.append(
            {
                **validate_upload(
                    upload.filename or "",
                    content,
                    max_file_bytes,
                    is_signature=True,
                ),
                "kind": "signature",
            }
        )

    for upload in request.files.getlist("documents"):
        content = upload.stream.read(max_file_bytes + 1)
        validated_files.append(
            {
                **validate_upload(
                    upload.filename or "",
                    content,
                    max_file_bytes,
                ),
                "kind": "document",
            }
        )

    return validated_files


def _existing_submission(submission_uuid):
    existing = frappe.db.get_value(
        "Job Applicant",
        {"submission_uuid": submission_uuid},
        ["name", "reference_number"],
        as_dict=True,
    )
    if not existing:
        return None
    return {
        "application_id": existing.name,
        "reference_number": existing.reference_number or existing.name,
    }


def _create_applicant(payload):
    candidate = payload["candidate"]
    declaration = payload["declaration"]
    applicant = frappe.get_doc(
        {
            "doctype": "Job Applicant",
            "applicant_name": candidate["name"],
            "email_id": candidate["email"],
            "phone_number": candidate["mobile"],
            "job_title": payload["source_job_opening"],
            "status": "Open",
            "date_of_birth": candidate["date_of_birth"],
            "father_husband_name": candidate["father_husband_name"],
            "address": candidate["address"],
            "qualifications": payload["qualifications"],
            "experiences": payload["experiences"],
            "declaration_text": declaration["text"],
            "declaration_text_version": declaration["text_version"],
            "declaration_accepted": declaration["accepted"],
            "declaration_typed_name": declaration["typed_name"],
            "submission_uuid": payload["submission_uuid"],
            "submitted_at": frappe.utils.now_datetime(),
            "submitted_ip": payload["submitted_ip"],
        }
    )
    applicant.insert()
    applicant.db_set("reference_number", applicant.name, update_modified=False)

    return {
        "application_id": applicant.name,
        "reference_number": applicant.name,
    }, applicant


def _save_private_files(applicant, uploads):
    created_files = {}
    signature_url = None

    try:
        for upload in uploads:
            content = upload["content"]
            content_hash = get_content_hash(content)
            existing_file = frappe.db.exists(
                "File",
                {"content_hash": content_hash, "is_private": 1},
            )
            filename = uuid.uuid4().hex + upload["extension"]
            attached_field = (
                "declaration_signature" if upload["kind"] == "signature" else None
            )
            previous_upload_flag = frappe.flags.get("recruitment_ingest_saving_file")
            frappe.flags.recruitment_ingest_saving_file = True
            try:
                file_doc = save_file(
                    filename,
                    content,
                    "Job Applicant",
                    applicant.name,
                    is_private=1,
                    df=attached_field,
                )
            finally:
                if previous_upload_flag:
                    frappe.flags.recruitment_ingest_saving_file = True
                else:
                    frappe.flags.pop("recruitment_ingest_saving_file", None)
            if (
                not existing_file
                and file_doc.attached_to_doctype == "Job Applicant"
                and file_doc.attached_to_name == applicant.name
            ):
                created_files.setdefault(file_doc.file_url, set()).add(file_doc.name)
            if attached_field:
                signature_url = file_doc.file_url

        if signature_url:
            applicant.db_set("declaration_signature", signature_url, update_modified=False)
    except Exception:
        cleanup_failed = False
        for file_url, file_names in created_files.items():
            other_references = set(
                frappe.get_all("File", filters={"file_url": file_url}, pluck="name")
            ) - file_names
            if other_references:
                continue
            try:
                delete_file(file_url)
            except OSError:
                cleanup_failed = True
        if cleanup_failed:
            raise IngestConfigurationError(
                "Private file cleanup failed after an upload error."
            ) from None
        raise


def _ingest(request):
    if request.method != "POST":
        raise IngestRequestError("POST is required.")
    if request.mimetype != "multipart/form-data":
        raise PayloadError("A multipart request is required.")

    max_request_bytes = _positive_env("RECRUITMENT_MAX_REQUEST_BYTES", 25 * 1024 * 1024)
    raw_body = request.get_data(cache=True)
    if len(raw_body) > max_request_bytes:
        raise UploadTooLargeError("The request exceeds the configured total size limit.")

    _authenticate_request(request, raw_body)

    payload = parse_payload(request.form.get("payload"))
    _enforce_applicant_ip_rate_limit(payload["submitted_ip"])

    max_file_bytes = _positive_env("RECRUITMENT_MAX_UPLOAD_BYTES", 5_000_000)
    uploads = _request_files(request, max_file_bytes)

    if not frappe.db.exists("Job Opening", payload["source_job_opening"]):
        raise PayloadError("The source Job Opening does not exist.")

    def create():
        return _create_applicant(payload)

    result, created = create_or_get_submission(
        payload["submission_uuid"],
        _existing_submission,
        create,
        frappe.DuplicateEntryError,
    )
    if not created:
        return result

    response, applicant = result
    if not frappe.has_permission("Job Applicant", "write", doc=applicant):
        raise IngestConfigurationError(
            "The ingest user cannot attach files to the created applicant."
        )
    _save_private_files(applicant, uploads)
    return response


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60, methods=["POST"])
def ingest():
    try:
        return _ingest(frappe.local.request)
    except RateLimitError as error:
        raise TooManyRequests(description=str(error)) from None
    except IngestRequestError as error:
        raise IngestHTTPError(error.status_code, str(error)) from None
