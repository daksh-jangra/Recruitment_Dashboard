"""Data methods for the HR screen. Each one checks the caller's role first.

HR roles have no document permissions, so Frappe's generic APIs refuse them;
these methods read the data on their behalf and return only what the role may
see. Read-only methods accept GET only; methods that change data will accept
POST only (Frappe checks the CSRF token on POST, never on GET).

Personal details (date of birth, mobile, address, father's/husband's name)
are returned only by view_personal (HR Admin and Manager), which records the
view once per person, applicant and day. Lists and Home never contain them or
applicant emails.
"""

import hashlib
import re
from datetime import timedelta

import frappe
from frappe.utils import add_days, getdate, now_datetime

from recruitment_dashboard.hiring import applicants, rules
from recruitment_dashboard.hiring.rules import STAGES, can_open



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
    # Interviews still going ahead: not cancelled, and the candidate is still
    # in Interview or On hold (review 2026-12-04), from the form only.
    live_interview = ("docstatus < 2 and coalesce(hr_cancelled, 0) = 0 and job_applicant in"
                      " (select name from `tabJob Applicant` where left(reference_number, 4) = 'SQF-'"
                      " and hr_stage in ('Interview', 'On hold'))")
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
                                  where i.job_applicant = ja.name and i.docstatus < 2
                                    and coalesce(i.hr_cancelled, 0) = 0)"""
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
                where docstatus = 0 and {live_interview} and scheduled_on < %(today)s""",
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
            where i.docstatus < 2 and coalesce(i.hr_cancelled, 0) = 0
              and left(ja.reference_number, 4) = 'SQF-' and ja.hr_stage in ('Interview', 'On hold')
              and i.scheduled_on = %(today)s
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


def _list_args(skip=()):
    raw = {key: value for key, value in (frappe.local.form_dict or {}).items()
           if key != "cmd" and key not in skip}
    unknown = set(raw) - {"stage", "q", "job", "teaching", "talent", "exp_min", "exp_max",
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
def list_neighbours(reference=None, **_kwargs):
    """Previous / Next on the applicant page and Standard CV (2026-12-07):
    this applicant's place in the Applications list with the given filters.
    Same roles and filter checks as the list; returns references only."""
    require_screen("applications")
    applicants.find_name(reference)  # unknown reference -> refused like the page
    return applicants.neighbours(_list_args(skip=("reference",)), reference)


@frappe.whitelist(methods=["GET"])
def get_applicant(reference=None):
    """Applicant page data, limited to the sections the caller's role may see.

    Read-only: opening a New application is recorded by mark_opened (POST),
    so the stage can never change through a GET request.
    """
    from recruitment_dashboard.hiring import interviews, stages

    require_screen("applications")
    name = applicants.find_name(reference)
    roles = _roles()
    view = applicants.applicant_view(name, roles)
    view["stage_options"] = stages.options(name, roles)
    view["interviews"] = interviews.applicant_interviews(name, roles)
    return view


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


@frappe.whitelist(methods=["POST"])
def view_personal(reference=None):
    """Personal details for HR Admin and Manager only, shown when the
    applicant page opens (the Reveal button went on 2026-12-09). The view is
    recorded (user, time, applicant, IP address) once per person, applicant
    and day, so reloading the page does not fill the log. No limit: opening
    applicants is normal work."""
    require_screen("applications")
    _require_any(rules.REVEAL_ROLES)
    name = applicants.find_name(reference)
    today = getdate(now_datetime())
    seen_today = frappe.db.exists("Hiring Event", {
        "applicant": name,
        "user": frappe.session.user,
        "event": "Personal details viewed",
        "creation": [">=", today],
    })
    if not seen_today:
        _record(name, "Personal details viewed", ip_address=getattr(frappe.local, "request_ip", None))
    details = applicants.personal_details(name)
    details["recorded"] = not seen_today
    return details


# Ten or more digits in a row (ignoring spaces and dashes) look like a phone number.
_PHONE_LIKE = rules.PHONE_LIKE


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

    from recruitment_dashboard.hiring import interviews

    if frappe.session.user == "Guest":
        raise frappe.PermissionError("Not permitted.")
    roles = _roles()
    name = applicants.find_name(reference)
    if rules.has_any(roles, rules.DOCUMENT_ROLES):
        require_screen("applications")
    elif rules.INTERVIEWER in roles:
        # Interviewer: CV and certificates of their own candidates, while access lasts.
        if not interviews.can_open_interviewer_document(frappe.session.user, name, slot):
            raise frappe.PermissionError("Not permitted.")
    else:
        raise frappe.PermissionError("Not permitted.")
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


# --- Stages and interviews (checkpoint 5) -------------------------------------


def _interview(interview):
    from recruitment_dashboard.hiring import interviews

    return interviews.get(interview)


def _yes(value):
    return value in ("1", 1, True, "true")


def _form(*keys):
    form = frappe.local.form_dict or {}
    return {k: form.get(k) for k in keys}


INTERVIEW_FORM = ("round", "mode", "date", "start", "end", "interviewers", "place",
                  "remind_day", "remind_hour", "send_invite")


@frappe.whitelist(methods=["POST"])
def move_stage(reference=None, target=None, expected=None, reason=None, details=None, send_email=None):
    """Stage button (HR Admin, HR Manager). The server checks the move is allowed
    from the current stage, and refuses if someone else moved it meanwhile."""
    from recruitment_dashboard.hiring import stages

    require_screen("applicant")
    _require_any(rules.STAGE_ROLES)
    name = applicants.find_name(reference)
    stage = stages.move(name, target, _roles(), expected=expected, reason=reason, details=details,
                        send_email=_yes(send_email))
    return {"stage": stage}


@frappe.whitelist(methods=["GET"])
def list_interviews():
    """Interviews screen: HR tabs (HR Admin, Manager) or "My interviews" (Interviewer)."""
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    if rules.has_any(_roles(), rules.SCHEDULE_ROLES):
        data = interviews.hr_lists()
        data["mode"] = "hr"
        data["reasons"] = list(rules.REJECT_REASONS)
    else:
        data = interviews.interviewer_list(frappe.session.user)
        data["mode"] = "interviewer"
    data["today"] = str(getdate(now_datetime()))
    return data


@frappe.whitelist(methods=["GET"])
def schedule_options():
    """Schedule form: candidates who may get an interview, their rounds, and the panel."""
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    _require_any(rules.SCHEDULE_ROLES)
    rows = frappe.get_all(
        applicants.DOCTYPE,
        filters={"hr_stage": ["in", list(rules.SCHEDULABLE_STAGES)], "reference_number": ["like", "SQF-%"]},
        fields=["name", "reference_number", "applicant_name", "job_title", "designation", "job_category", "hr_stage"],
        order_by="applicant_name asc",
        limit=500,
    )
    titles = dict(frappe.get_all("Job Opening", fields=["name", "job_title"], as_list=True))
    return {
        "candidates": [{
            "reference": r.reference_number,
            "applicant_name": r.applicant_name,
            "job_title": titles.get(r.job_title) or r.designation or r.job_title,
            "stage": r.hr_stage,
            "rounds": list(rules.rounds_for_category(r.job_category)),
        } for r in rows],
        "panel": interviews.panel_users(),
        "modes": list(rules.INTERVIEW_MODES),
        "today": str(getdate(now_datetime())),
    }


@frappe.whitelist(methods=["POST"])
def schedule_interview(reference=None, **_kwargs):
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    _require_any(rules.SCHEDULE_ROLES)
    name = applicants.find_name(reference)
    doc = interviews.schedule(name, _form(*INTERVIEW_FORM))
    return {"interview": doc.name}


@frappe.whitelist(methods=["POST"])
def change_interview(interview=None, **_kwargs):
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    _require_any(rules.SCHEDULE_ROLES)
    doc = interviews.change(_interview(interview), _form(*INTERVIEW_FORM))
    return {"interview": doc.name}


@frappe.whitelist(methods=["POST"])
def cancel_interview(interview=None):
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    _require_any(rules.SCHEDULE_ROLES)
    interviews.cancel(_interview(interview))
    return {"cancelled": True}


@frappe.whitelist(methods=["POST"])
def decide_interview(interview=None, decision=None, reason=None, details=None, send_email=None):
    """Select / Next round / Reject after an interview (HR Admin, HR Manager)."""
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    _require_any(rules.DECIDE_ROLES)
    label = interviews.decide(_interview(interview), decision, _roles(), reason=reason, details=details,
                              send_email=_yes(send_email))
    return {"decision": label}


@frappe.whitelist(methods=["GET"])
def get_interview_candidate(reference=None):
    """The limited candidate page for a panel member (applicant-interviewer mockup)."""
    from recruitment_dashboard.hiring import interviews

    require_screen("interview_candidate")
    name = applicants.find_name(reference)
    try:
        return interviews.candidate_view(name, frappe.session.user, _roles())
    except frappe.PermissionError:
        # Same answer as an unknown reference, so nobody learns who applied.
        raise frappe.DoesNotExistError("Application not found.")


@frappe.whitelist(methods=["POST"])
def give_feedback(interview=None, ratings=None, result=None, comments=None):
    """Feedback from a panel member: once, from the interview's start time."""
    from recruitment_dashboard.hiring import interviews

    require_screen("interviews")
    _require_any(rules.PANEL_ROLES)
    interviews.give_feedback(_interview(interview), frappe.session.user, ratings, result, comments)
    return {"sent": True}


# --- Saved filters (checkpoint 6) ---------------------------------------------
# Personal to each person: every query is limited to the caller's own rows, so
# nobody can see, use or delete someone else's saved filters.

SAVED_FILTER = "Hiring Saved Filter"


def _my_filters():
    rows = frappe.get_all(SAVED_FILTER, filters={"user": frappe.session.user},
                          fields=["name", "label", "filters"], order_by="label asc", ignore_permissions=True)
    out = []
    for row in rows:
        try:
            values = frappe.parse_json(row.filters) or {}
        except Exception:
            values = {}
        out.append({"id": row.name, "label": row.label, "filters": rules.upgrade_saved_filter(values)})
    return out


@frappe.whitelist(methods=["GET"])
def list_saved_filters():
    """The caller's own saved filters on the applications list."""
    require_screen("applications")
    return {"filters": _my_filters(), "limit": rules.MAX_SAVED_FILTERS}


@frappe.whitelist(methods=["POST"])
def save_filter(label=None, filters=None):
    """Save the current list filter under a name (max 20 per person).

    The filter is checked with the same rules as the list itself, and saving
    under an existing name of yours replaces it.
    """
    require_screen("applications")
    problem = rules.check_filter_label(label)
    if problem:
        frappe.throw(problem, frappe.ValidationError)
    label = label.strip()
    try:
        raw = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    except Exception:
        raw = None
    if not isinstance(raw, dict) or set(raw) - set(rules.SAVED_FILTER_KEYS):
        frappe.throw("Invalid filter.", frappe.ValidationError)
    try:
        values = rules.saved_filter_values(rules.parse_list_args({k: str(v) for k, v in raw.items()}))
    except ValueError:
        frappe.throw("Invalid filter.", frappe.ValidationError)

    user = frappe.session.user
    existing = frappe.db.get_value(SAVED_FILTER, {"user": user, "label": label}, "name")
    if existing:
        frappe.db.set_value(SAVED_FILTER, existing, "filters", frappe.as_json(values, indent=None))
    else:
        # Lock the person's row so two quick saves cannot both pass the limit.
        frappe.db.sql("select name from `tabUser` where name = %s for update", user)
        if frappe.db.count(SAVED_FILTER, {"user": user}) >= rules.MAX_SAVED_FILTERS:
            frappe.throw(f"You can keep up to {rules.MAX_SAVED_FILTERS} saved filters. "
                         "Delete one first.", frappe.ValidationError)
        frappe.get_doc({"doctype": SAVED_FILTER, "user": user, "label": label,
                        "filters": frappe.as_json(values, indent=None)}).insert(ignore_permissions=True)
    return {"filters": _my_filters()}


@frappe.whitelist(methods=["POST"])
def delete_filter(id=None):  # noqa: A002 (name used by the screen)
    """Delete one of the caller's own saved filters."""
    require_screen("applications")
    if not id or frappe.db.get_value(SAVED_FILTER, id, "user") != frappe.session.user:
        raise frappe.DoesNotExistError("Saved filter not found.")
    frappe.delete_doc(SAVED_FILTER, id, ignore_permissions=True, force=True)
    return {"filters": _my_filters()}


# --- Audit log and HR team (checkpoint 7) -------------------------------------


@frappe.whitelist(methods=["GET"])
def list_audit(**_kwargs):
    """Audit log (HR Admin, HR Manager, Auditor). Read-only; references, never names."""
    from recruitment_dashboard.hiring import audit

    require_screen("audit")
    raw = {key: value for key, value in (frappe.local.form_dict or {}).items() if key != "cmd"}
    if set(raw) - {"who", "kind", "reference", "date_from", "date_to", "page"}:
        frappe.throw("Unknown filter.", frappe.ValidationError)
    try:
        args = rules.parse_audit_args(raw)
    except ValueError:
        frappe.throw("Invalid filter.", frappe.ValidationError)
    return audit.list_audit(args)


@frappe.whitelist(methods=["GET"])
def get_team():
    """Settings > HR team (HR Admin): who has an HR role, whether the email
    code is required, last sign-in and whether the account is locked now."""
    from frappe.auth import get_login_attempt_tracker
    from frappe.twofactor import two_factor_is_enabled

    require_screen("settings")
    rows = frappe.db.sql(
        """select u.name, u.full_name, u.enabled, u.last_login, group_concat(r.role) as roles
           from `tabUser` u join `tabHas Role` r on r.parent = u.name and r.parenttype = 'User'
           where r.role in %(roles)s group by u.name order by u.full_name""",
        {"roles": tuple(rules.HIRING_ROLES)},
        as_dict=True,
    )
    team = []
    for row in rows:
        tracker = get_login_attempt_tracker(row.name, raise_locked_exception=False)
        team.append({
            "name": row.full_name or row.name,
            "email": row.name,
            "role": rules.role_label((row.roles or "").split(",")),
            "active": bool(row.enabled),
            "email_code": bool(two_factor_is_enabled(user=row.name)),
            "last_sign_in": applicants._iso(row.last_login),
            "locked": not tracker.is_user_allowed(),
        })
    return {
        "team": team,
        "session_hours": (frappe.db.get_single_value("System Settings", "session_expiry") or "").split(":")[0],
        "code_minutes": 5,
    }


# --- Clearing out old applications (checkpoint 8) -------------------------------
# Settings, HR Admin only (rules.SCREEN_ROLES["settings"]). Deleting is POST
# only and needs the reference typed again as `confirm`.

_BLOCKED_TEXT = {
    "joined": "This person has joined. Joined applications are never deleted.",
    "employee_record": "This application is linked to an offer or employee record, so it cannot be deleted here.",
}


@frappe.whitelist(methods=["GET"])
def get_clean_out():
    """What the nightly clean-out will delete, what is undecided for over a
    year, and the deletions so far."""
    from recruitment_dashboard.hiring import retention

    require_screen("settings")
    due = retention.due()
    return {
        "months": {"rejected": rules.KEEP_REJECTED_MONTHS, "talent": rules.KEEP_TALENT_POOL_MONTHS,
                   "undecided": rules.LIST_UNDECIDED_MONTHS},
        "due": [{"reference": r.reference, "job_title": r.job_title, "rejected_at": applicants._iso(r.rejected_at),
                 "talent_pool": bool(r.talent_pool)} for r in due],
        "undecided": [{"reference": r.reference, "job_title": r.job_title, "stage": r.stage,
                       "since": applicants._iso(r.since)} for r in retention.undecided()],
        "reasons": [{"key": k, "label": v} for k, v in rules.DELETE_REASONS.items()],
        "log": retention.deletion_log(),
    }


@frappe.whitelist(methods=["GET"])
def check_deletion(reference=None):
    """Before deleting on request: which application this is, and whether it may be deleted."""
    from recruitment_dashboard.hiring import retention

    require_screen("settings")
    name = applicants.find_name(reference)
    row = frappe.db.get_value("Job Applicant", name, ["job_title", "hr_stage", "received_at", "creation"], as_dict=True)
    row.job_title = frappe.db.get_value("Job Opening", row.job_title, "job_title") or row.job_title
    problem = retention.blocker(name)
    return {
        "reference": reference, "job_title": row.job_title, "stage": row.hr_stage or "New",
        "applied_at": applicants._iso(row.received_at or row.creation),
        "can_delete": problem is None, "problem": _BLOCKED_TEXT.get(problem),
    }


@frappe.whitelist(methods=["POST"])
def delete_on_request(reference=None, confirm=None, reason=None):
    """Permanently delete one application (HR Admin). No recycle bin; the
    applicant is not emailed; history keeps the reference number only."""
    from recruitment_dashboard.hiring import retention

    require_screen("settings")
    if reason not in rules.DELETE_REASONS:
        frappe.throw("Choose a reason.", frappe.ValidationError)
    name = applicants.find_name(reference)
    if confirm != reference:
        frappe.throw("Type the reference number again to confirm.", frappe.ValidationError)
    try:
        retention.delete_application(name, rules.DELETE_REASONS[reason], user=frappe.session.user,
                                     ip=getattr(frappe.local, "request_ip", None))
    except retention.CannotDelete as exc:
        frappe.throw(_BLOCKED_TEXT.get(str(exc), "This application cannot be deleted."), frappe.ValidationError)
    return {"reference": reference, "log": retention.deletion_log()}
