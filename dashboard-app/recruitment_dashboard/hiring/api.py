"""Data methods for the HR screen. Each one checks the caller's role first.

HR roles have no document permissions, so Frappe's generic APIs refuse them;
these methods read the data on their behalf and return only what the role may
see. Read-only methods accept GET only; methods that change data will accept
POST only (Frappe checks the CSRF token on POST, never on GET).

Personal details (date of birth, mobile, address, father's/husband's name)
are returned only by reveal_personal, which records every call. Lists and
Home never contain them or applicant emails.
"""

import hashlib
import re
from datetime import timedelta

import frappe
from frappe.utils import add_days, getdate, now_datetime

from recruitment_dashboard.hiring import applicants, rules
from recruitment_dashboard.hiring.rules import STAGES, can_open

# Reveal limit per user (not per IP address: HR may share an office network).
REVEAL_LIMIT = 20
REVEAL_WINDOW_SECONDS = 10 * 60


def require_screen(screen):
    """Refuse the call unless the signed-in user may open this screen."""
    if frappe.session.user == "Guest" or not can_open(screen, frappe.get_roles()):
        raise frappe.PermissionError("Not permitted.")


def _week(today):
    start = today - timedelta(days=today.weekday())  # Monday
    return start, add_days(start, 6)


def _count(sql, values=None):
    return int(frappe.db.sql(sql, values or {})[0][0] or 0)


@frappe.whitelist(methods=["GET"])
def get_home():
    """Counts for the Home screen (HR Admin, HR Manager, Auditor)."""
    require_screen("home")

    now = now_datetime()
    today = getdate(now)
    week_start, week_end = _week(today)
    month_start = today.replace(day=1)
    values = {
        "week_start": week_start,
        "week_end": week_end,
        "month_start": month_start,
        "today": today,
        "three_days_ago": now - timedelta(days=3),
    }

    stages = dict.fromkeys(STAGES, 0)
    for stage, count in frappe.db.sql(
        """select coalesce(nullif(hr_stage, ''), 'New') as stage, count(*)
           from `tabJob Applicant` where left(reference_number, 4) = 'SQF-' group by stage"""
    ):
        if stage in stages:
            stages[stage] += int(count)

    received = "date(coalesce(received_at, creation))"
    stage_date = "date(coalesce(hr_stage_since, received_at, creation))"
    live_interview = "docstatus < 2"
    FORM = "left(reference_number, 4) = 'SQF-'"  # only applications from the form

    details = {
        "new_this_week": _count(
            f"select count(*) from `tabJob Applicant` where {FORM} and {received} >= %(week_start)s", values
        ),
        "under_review_over_3_days": _count(
            """select count(*) from `tabJob Applicant`
               where left(reference_number, 4) = 'SQF-' and hr_stage = 'Under review'
                 and coalesce(hr_stage_since, received_at, creation) < %(three_days_ago)s""",
            values,
        ),
        "shortlisted_without_interview": _count(
            f"""select count(*) from `tabJob Applicant` ja
                where left(ja.reference_number, 4) = 'SQF-' and ja.hr_stage = 'Shortlisted'
                  and not exists (select 1 from `tabInterview` i
                                  where i.job_applicant = ja.name and i.{live_interview})"""
        ),
        "interviews_this_week": _count(
            f"""select count(*) from `tabInterview`
                where {live_interview} and scheduled_on between %(week_start)s and %(week_end)s""",
            values,
        ),
        "interviews_today": _count(
            f"select count(*) from `tabInterview` where {live_interview} and scheduled_on = %(today)s",
            values,
        ),
        "feedback_waiting": _count(
            f"""select count(*) from `tabInterview`
                where {live_interview} and status = 'Pending' and scheduled_on < %(today)s""",
            values,
        ),
        "rejected_this_week": _count(
            f"""select count(*) from `tabJob Applicant`
                where {FORM} and hr_stage = 'Rejected' and {stage_date} >= %(week_start)s""",
            values,
        ),
        "joined_this_month": _count(
            f"""select count(*) from `tabJob Applicant`
                where {FORM} and hr_stage = 'Joined' and {stage_date} >= %(month_start)s""",
            values,
        ),
    }

    # Applicants by job role (matched by Job Opening ID, never by title).
    titles = dict(frappe.get_all("Job Opening", fields=["name", "job_title"], as_list=True))
    by_job = {}
    for job_id, stage, count in frappe.db.sql(
        """select job_title, coalesce(nullif(hr_stage, ''), 'New') as stage, count(*)
           from `tabJob Applicant` where left(reference_number, 4) = 'SQF-' group by job_title, stage"""
    ):
        row = by_job.setdefault(
            job_id,
            {"job_id": job_id, "title": titles.get(job_id) or job_id or "-", "counts": dict.fromkeys(STAGES, 0), "total": 0},
        )
        if stage in row["counts"]:
            row["counts"][stage] += int(count)
        row["total"] += int(count)
    by_role = sorted(by_job.values(), key=lambda row: (-row["total"], row["title"]))

    # Today's interviews: time, candidate name, job role, round. No contact details.
    today_list = []
    for iv in frappe.db.sql(
        f"""select i.from_time, i.to_time, i.interview_round, ja.applicant_name, ja.reference_number, ja.job_title
            from `tabInterview` i join `tabJob Applicant` ja on ja.name = i.job_applicant
            where i.{live_interview} and left(ja.reference_number, 4) = 'SQF-' and i.scheduled_on = %(today)s
            order by i.from_time""",
        values,
        as_dict=True,
    ):
        today_list.append({
            "from_time": str(iv.from_time or "")[:5],
            "to_time": str(iv.to_time or "")[:5],
            "round": iv.interview_round,
            "applicant_name": iv.applicant_name,
            "reference": iv.reference_number,
            "job_title": titles.get(iv.job_title) or iv.job_title,
        })

    return {
        "today": str(today),
        "week_start": str(week_start),
        "week_end": str(week_end),
        "stages": stages,
        "total": sum(stages.values()),
        "details": details,
        "by_role": by_role,
        "total_posts": len(titles),
        "interviews_today": today_list,
    }


# --- Applications (checkpoint 3) ---------------------------------------------


def _roles():
    return frappe.get_roles()


def _require_any(allowed):
    if frappe.session.user == "Guest" or not rules.has_any(_roles(), allowed):
        raise frappe.PermissionError("Not permitted.")


def _record(name, event, **fields):
    fields = {k: v for k, v in fields.items() if v is not None}
    frappe.get_doc({
        "doctype": "Hiring Event",
        "applicant": name,
        "event": event,
        "user": frappe.session.user,
        **fields,
    }).insert(ignore_permissions=True)


def _list_args():
    raw = {key: value for key, value in (frappe.local.form_dict or {}).items() if key != "cmd"}
    unknown = set(raw) - {"stage", "q", "job", "ctet", "bed", "exp_min", "exp_max",
                          "applied", "sort", "order", "page"}
    if unknown:
        frappe.throw("Unknown filter.", frappe.ValidationError)
    try:
        return rules.parse_list_args(raw)
    except ValueError:
        frappe.throw("Invalid filter.", frappe.ValidationError)


@frappe.whitelist(methods=["GET"])
def list_applications(**_kwargs):
    """Applications list: non-sensitive columns only (HR Admin, Manager, Auditor)."""
    require_screen("applications")
    return applicants.list_applications(_list_args())


@frappe.whitelist(methods=["GET"])
def get_applicant(reference=None):
    """Applicant page data, limited to the sections the caller's role may see.

    Read-only: opening a New application is recorded by mark_opened (POST),
    so the stage can never change through a GET request.
    """
    require_screen("applications")
    name = applicants.find_name(reference)
    return applicants.applicant_view(name, _roles())


@frappe.whitelist(methods=["POST"])
def mark_opened(reference=None):
    """First open by HR Admin or Manager moves New to Under review (decision 6).

    The row is locked first, so two people opening it at once record one move.
    Returns the stage after the call. The Auditor opening it changes nothing.
    """
    require_screen("applications")
    name = applicants.find_name(reference)
    if not rules.has_any(_roles(), rules.AUTO_REVIEW_ROLES):
        return {"stage": frappe.db.get_value(applicants.DOCTYPE, name, "hr_stage") or "New", "moved": False}
    current = frappe.db.sql(
        "select coalesce(nullif(hr_stage, ''), 'New') from `tabJob Applicant` where name = %(name)s for update",
        {"name": name},
    )[0][0]
    if current != "New":
        return {"stage": current, "moved": False}
    frappe.db.set_value(applicants.DOCTYPE, name,
                        {"hr_stage": "Under review", "hr_stage_since": now_datetime()},
                        update_modified=False)
    _record(name, "Stage changed", from_stage="New", to_stage="Under review")
    return {"stage": "Under review", "moved": True}


def _check_reveal_limit():
    key = frappe.cache.make_key(f"hiring:reveal:{frappe.session.user}")
    frappe.cache.set(key, 0, ex=REVEAL_WINDOW_SECONDS, nx=True)
    if frappe.cache.incrby(key, 1) > REVEAL_LIMIT:
        frappe.throw("Too many reveals. Please wait a few minutes.", frappe.RateLimitExceededError)


@frappe.whitelist(methods=["POST"])
def reveal_personal(reference=None):
    """Personal details for HR Admin and Manager only. Every call is recorded
    (user, time, applicant, IP address) and limited per user."""
    require_screen("applications")
    _require_any(rules.REVEAL_ROLES)
    name = applicants.find_name(reference)
    _check_reveal_limit()
    _record(name, "Personal details revealed", ip_address=getattr(frappe.local, "request_ip", None))
    return applicants.personal_details(name)


# Ten or more digits in a row (ignoring spaces and dashes) look like a phone number.
_PHONE_LIKE = re.compile(r"(?:\d[\s-]?){10,}")


@frappe.whitelist(methods=["POST"])
def add_note(reference=None, note=None):
    """Add an HR note (HR Admin and Manager). Notes must not hold personal details."""
    require_screen("applications")
    _require_any(rules.NOTE_WRITE_ROLES)
    name = applicants.find_name(reference)
    text = (note or "").strip() if isinstance(note, str) else ""
    if not text:
        frappe.throw("Write a note first.", frappe.ValidationError)
    if len(text) > rules.MAX_NOTE_LENGTH:
        frappe.throw(f"Notes can be up to {rules.MAX_NOTE_LENGTH} characters.", frappe.ValidationError)
    if _PHONE_LIKE.search(text):
        frappe.throw("This note looks like it contains a phone number. Please remove it.",
                     frappe.ValidationError)
    frappe.get_doc({"doctype": "Hiring Note", "applicant": name, "note": text}).insert(ignore_permissions=True)
    _record(name, "Note added")
    return {"ok": True}


# --- Documents and application records (checkpoint 4) ------------------------

FILE_METHODS = ("recruitment_dashboard.hiring.api.open_document", "recruitment_dashboard.hiring.api.open_record")


def _check_document_limit():
    key = frappe.cache.make_key(f"hiring:docs:{frappe.session.user}")
    frappe.cache.set(key, 0, ex=rules.DOCUMENT_WINDOW_SECONDS, nx=True)
    if frappe.cache.incrby(key, 1) > rules.DOCUMENT_LIMIT:
        frappe.throw("Too many documents opened. Please wait a few minutes.", frappe.RateLimitExceededError)


def _send_file(content, filename, mime, download):
    """Reply with the file itself (Frappe's "download" response type)."""
    frappe.local.response.filename = filename
    frappe.local.response.filecontent = content
    frappe.local.response.type = "download"
    frappe.local.response.content_type = mime
    frappe.local.response.display_content_as = "attachment" if download else "inline"


@frappe.whitelist(methods=["GET"])
def get_documents(reference=None):
    """Document viewer data: slots with scan state (HR Admin, Manager) and record versions."""
    from recruitment_dashboard.hiring import documents

    require_screen("documents")
    roles = _roles()
    name = applicants.find_name(reference)
    can_documents = rules.has_any(roles, rules.DOCUMENT_ROLES)
    return {
        "reference": reference,
        "applicant_name": frappe.db.get_value(applicants.DOCTYPE, name, "applicant_name"),
        # The Auditor gets no uploaded documents at all, only the masked record.
        "documents": documents.document_rows(name) if can_documents else None,
        "records": documents.record_rows(name) if rules.has_any(roles, rules.RECORD_ROLES) else [],
        "can_regenerate": rules.has_any(roles, rules.REGENERATE_ROLES),
    }


@frappe.whitelist(methods=["GET"])
def open_document(reference=None, slot=None, download=None):
    """Send one scanned-clean document (HR Admin, Manager). Every view and download
    is recorded. Unscanned and quarantined files are refused.

    GET so the browser can show it in the page; the sign-in cookie is SameSite=Lax,
    so other websites cannot load it in the background with the user's session."""
    from recruitment_dashboard.hiring import documents

    require_screen("applications")
    _require_any(rules.DOCUMENT_ROLES)
    name = applicants.find_name(reference)
    found = rules.slot_for_key(slot)
    if not found:
        raise frappe.DoesNotExistError("Document not found.")
    field, label = found
    file_url = frappe.db.get_value(applicants.DOCTYPE, name, field)
    ext = rules.file_type(file_url)
    state = frappe.db.get_value("Hiring Document", {"applicant": name, "field": field}, ["status", "file_url"], as_dict=True)
    if not file_url or not ext:
        raise frappe.DoesNotExistError("Document not found.")
    if not state or state.file_url != file_url or state.status != rules.SCAN_CLEAN:
        frappe.throw("This document has not passed the virus scan and cannot be opened.", frappe.PermissionError)
    _check_document_limit()
    content = documents.read_file(file_url)
    if content is None:
        raise frappe.DoesNotExistError("Document not found.")
    is_download = download in ("1", 1, True, "true")
    _record(name, "Document downloaded" if is_download else "Document opened", detail=label)
    frappe.db.commit()  # the record of the view is kept even though the reply is a file
    _send_file(content, rules.download_name(reference, slot, file_url), rules.VIEWABLE_TYPES[ext], is_download)


@frappe.whitelist(methods=["GET"])
def open_record(reference=None, version=None, download=None):
    """Send one version of the application record PDF (HR Admin, Manager, Auditor). Recorded."""
    from recruitment_dashboard.hiring import documents

    require_screen("applications")
    _require_any(rules.RECORD_ROLES)
    name = applicants.find_name(reference)
    if not (isinstance(version, str) and version.isdigit()):
        raise frappe.DoesNotExistError("Record not found.")
    record = frappe.db.get_value("Application Record", {"applicant": name, "version": int(version)},
                                 ["file_url", "sha256"], as_dict=True)
    if not record:
        raise frappe.DoesNotExistError("Record not found.")
    _check_document_limit()
    content = documents.read_file(record.file_url)
    if content is None or hashlib.sha256(content).hexdigest() != record.sha256:
        # Never serve a record that no longer matches its fingerprint.
        frappe.throw("This record could not be verified.", frappe.ValidationError)
    is_download = download in ("1", 1, True, "true")
    _record(name, "Application record opened", detail=f"version {int(version)}")
    frappe.db.commit()
    _send_file(content, f"{reference}-record-v{int(version)}.pdf", "application/pdf", is_download)


@frappe.whitelist(methods=["POST"])
def regenerate_record(reference=None):
    """New version of the application record (HR Admin only). Old versions stay unchanged."""
    from recruitment_dashboard.hiring import documents

    require_screen("applications")
    _require_any(rules.REGENERATE_ROLES)
    name = applicants.find_name(reference)
    if frappe.db.count("Hiring Document", {"applicant": name, "status": rules.SCAN_PENDING}):
        frappe.throw("Some documents are still being scanned. Please try again shortly.", frappe.ValidationError)
    record = documents.create_record(name, frappe.session.user)
    return {"version": record.version, "sha256": record.sha256}


def file_response_headers(response=None, request=None):
    """after_request hook: protective headers on document and record replies.

    nosniff: the browser must use our type (PDF/JPEG/PNG), never guess HTML.
    CSP: nothing inside the file may load or run anything; only our own pages
    may show it in a frame. no-store: not kept in shared or browser caches."""
    if response is None or request is None:
        return
    path = request.path or ""
    if not any(path == "/api/method/" + method for method in FILE_METHODS):
        return
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
        "object-src 'self'; frame-ancestors 'self'"
    )
