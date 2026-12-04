"""Clearing out old applications (phase 3, checkpoint 8).

Agreed 2026-12-03 (the backup half of checkpoint 8 was dropped 2026-12-04):
  - Rejected applications are deleted 12 months after the rejection, or
    24 months if the applicant agreed to the talent pool.
  - Applications still being decided are never deleted automatically; the ones
    older than 12 months are only listed for HR Admin.
  - Joined applications are never deleted, automatically or on request.
  - HR Admin can delete one application when the applicant asks, by typing its
    reference number and choosing a reason ("Applicant asked" or "Other").
  - Nothing goes to a recycle bin, and the applicant is not emailed.
  - The audit trail stays: every Hiring Event row is kept with the reference
    number only (applicant link and free-text reason removed), and an
    "Application deleted" entry says when, why and by whom. No names.

What one application owns, and is deleted with it:
  Job Applicant (with its qualification and experience rows), its files
  (CV, photo, proofs, signature, application record PDFs) on disk and as
  File records, files held by the virus scan, Hiring Document / Hiring Note /
  Application Record rows, interviews and their feedback (HRMS), queued
  emails, and Frappe's comments, versions, activity, communications, to-dos
  and notifications that point at the application or its interviews.
A file with the same content as another application's file is shared on disk
(Frappe stores identical content once) and stays for the other application.
"""
import hashlib
import os

import frappe
from frappe.utils import add_months, cint, now_datetime

from recruitment_dashboard.hiring import rules
from recruitment_dashboard.hiring.applicants import JOB_TITLE_SQL, JOINS

DOCTYPE = "Job Applicant"
INTERVIEW = "Interview"
FEEDBACK = "Interview Feedback"
EVENT = "Hiring Event"
DELETED = "Application deleted"
# Records that make an applicant part of an employee's history (HRMS / ERPNext).
EMPLOYEE_LINKS = ("Job Offer", "Appointment Letter", "Employee Onboarding", "Employee")
# At most this many applications per nightly run; the rest wait for the next night.
BATCH = 200
# Frappe records that may point at an application or an interview:
# (doctype, field holding the doctype, field holding the name).
POINTERS = (
    ("Comment", "reference_doctype", "reference_name"),
    ("Version", "ref_doctype", "docname"),
    ("Activity Log", "reference_doctype", "reference_name"),
    ("Communication", "reference_doctype", "reference_name"),
    ("ToDo", "reference_type", "reference_name"),
    ("Notification Log", "document_type", "document_name"),
    ("Email Queue", "reference_doctype", "reference_name"),
)


class CannotDelete(Exception):
    """The application may not be deleted (for example it has Joined)."""


def _cutoffs(now=None):
    now = now or now_datetime()
    return {
        "rejected": add_months(now, -rules.KEEP_REJECTED_MONTHS),
        "talent": add_months(now, -rules.KEEP_TALENT_POOL_MONTHS),
        "undecided": add_months(now, -rules.LIST_UNDECIDED_MONTHS),
    }


def due(now=None, limit=BATCH):
    """Rejected applications whose time is up, oldest first."""
    cut = _cutoffs(now)
    return frappe.db.sql(
        f"""select ja.name, coalesce(nullif(ja.reference_number, ''), ja.name) as reference,
                  {JOB_TITLE_SQL} as job_title,
                  ja.hr_stage_since as rejected_at, coalesce(ja.talent_pool_consent, 0) as talent_pool
           {JOINS}
           where ja.hr_stage = 'Rejected' and ja.hr_stage_since is not null
             and ((coalesce(ja.talent_pool_consent, 0) = 0 and ja.hr_stage_since < %(rejected)s)
                  or (coalesce(ja.talent_pool_consent, 0) = 1 and ja.hr_stage_since < %(talent)s))
           order by ja.hr_stage_since, ja.name
           limit %(limit)s""",
        {"rejected": cut["rejected"], "talent": cut["talent"], "limit": limit},
        as_dict=True,
    )


def undecided(now=None, limit=BATCH):
    """Applications not yet decided (not Joined, not Rejected) and untouched for
    over 12 months. Listed for HR Admin only; never deleted automatically."""
    cut = _cutoffs(now)
    return frappe.db.sql(
        f"""select coalesce(nullif(ja.reference_number, ''), ja.name) as reference,
                  {JOB_TITLE_SQL} as job_title,
                  coalesce(nullif(ja.hr_stage, ''), 'New') as stage,
                  coalesce(ja.hr_stage_since, ja.received_at, ja.creation) as since
           {JOINS}
           where coalesce(nullif(ja.hr_stage, ''), 'New') in %(stages)s
             and coalesce(ja.hr_stage_since, ja.received_at, ja.creation) < %(cut)s
           order by since, ja.name
           limit %(limit)s""",
        {"stages": rules.ACTIVE_STAGES, "cut": cut["undecided"], "limit": limit},
        as_dict=True,
    )


def blocker(name):
    """Why this application may not be deleted, or None."""
    stage = frappe.db.get_value(DOCTYPE, name, "hr_stage")
    if stage == "Joined":
        return "joined"
    for doctype in EMPLOYEE_LINKS:
        if (frappe.db.exists("DocType", doctype) and frappe.get_meta(doctype).has_field("job_applicant")
                and frappe.db.exists(doctype, {"job_applicant": name})):
            return "employee_record"
    return None


def _md5(path):
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _held_files_to_remove(name):
    """Files of this application held by the virus scan, not shared with
    another application. They sit in private/quarantine, named by their
    SHA-256; File.content_hash is the MD5 of the same content."""
    from recruitment_dashboard.hiring.documents import quarantine_dir

    urls = set(frappe.get_all("Hiring Document", filters={"applicant": name, "status": rules.SCAN_QUARANTINED},
                              pluck="file_url"))
    hashes = set()
    for url in urls:
        if frappe.db.exists("Hiring Document", {"file_url": url, "applicant": ["!=", name]}):
            continue  # Same content as another application's file.
        hashes.update(h for h in frappe.get_all("File", filters={"file_url": url}, pluck="content_hash") if h)
    if not hashes:
        return []
    folder = quarantine_dir()
    return [os.path.join(folder, f) for f in os.listdir(folder)
            if f.endswith(".held") and _md5(os.path.join(folder, f)) in hashes]


def _delete_pointers(doctype, names):
    """Frappe's own records (comments, versions, emails...) about these documents."""
    if not names:
        return
    for target, type_field, name_field in POINTERS:
        if not frappe.db.exists("DocType", target):
            continue
        rows = frappe.get_all(target, filters={type_field: doctype, name_field: ["in", names]}, pluck="name")
        if not rows:
            continue
        if target == "Email Queue":
            frappe.db.delete("Email Queue Recipient", {"parent": ["in", rows]})
        if target == "Communication":
            frappe.db.delete("Communication Link", {"parent": ["in", rows]})
        frappe.db.delete(target, {"name": ["in", rows]})


def _delete_doc(doctype, name):
    # force: links are removed in order here. ignore_on_trash: HRMS's own
    # clean-up hooks are replaced by this module, but a File keeps its hook,
    # because that is what removes the file from disk (File.on_trash).
    # delete_permanently: no Deleted Document copy (no recycle bin, agreed 2026-12-03).
    frappe.delete_doc(doctype, name, force=True, ignore_permissions=True, ignore_on_trash=doctype != "File",
                      delete_permanently=True)


def delete_application(name, why, user=None, ip=None):
    """Delete one application and everything it owns; keep its history rows
    with the reference number only. `why` is a short text with no personal
    data. Returns the reference number. Raises CannotDelete."""
    row = frappe.db.get_value(DOCTYPE, name, ["name", "reference_number"], as_dict=True)
    if not row:
        raise frappe.DoesNotExistError("Application not found.")
    problem = blocker(name)
    if problem:
        raise CannotDelete(problem)
    reference = row.reference_number or row.name

    # 1. Interviews and their feedback (submitted ones are marked cancelled
    #    first, because Frappe refuses to delete a submitted record).
    interviews = frappe.get_all(INTERVIEW, filters={"job_applicant": name}, pluck="name")
    feedback = frappe.get_all(FEEDBACK, filters={"job_applicant": name}, pluck="name")
    if interviews:
        feedback = sorted(set(feedback) | set(frappe.get_all(FEEDBACK, filters={"interview": ["in", interviews]},
                                                              pluck="name")))
    for doctype, names in ((FEEDBACK, feedback), (INTERVIEW, interviews)):
        for doc_name in names:
            if frappe.db.get_value(doctype, doc_name, "docstatus") == 1:
                frappe.db.set_value(doctype, doc_name, "docstatus", 2, update_modified=False)
            _delete_doc(doctype, doc_name)
        _delete_pointers(doctype, names)

    # 2. Our own records about the application. History is kept, anonymised.
    held = _held_files_to_remove(name)
    for doctype in ("Hiring Document", "Hiring Note", "Application Record"):
        frappe.db.delete(doctype, {"applicant": name})
    frappe.db.sql(
        """update `tabHiring Event` set reference_number = %(ref)s, applicant = null, reason = null
           where applicant = %(name)s""",
        {"ref": reference, "name": name},
    )

    # 3. Files. Frappe removes a file from disk only when no other File record
    #    has the same content (File._delete_file_on_disk).
    for file_name in frappe.get_all("File", filters={"attached_to_doctype": DOCTYPE, "attached_to_name": name},
                                    pluck="name"):
        _delete_doc("File", file_name)

    # 4. The application itself (with its child rows), then Frappe's records
    #    about it, including the "Attachment Removed" comments step 3 added.
    _delete_doc(DOCTYPE, name)
    _delete_pointers(DOCTYPE, [name])

    # 5. One audit entry: when, why and by whom. Reference number only.
    entry = frappe.get_doc({"doctype": EVENT, "reference_number": reference, "event": DELETED,
                            "detail": (why or "")[:140], "user": user, "ip_address": ip})
    entry.flags.ignore_mandatory = True  # No applicant to link to any more.
    entry.insert(ignore_permissions=True)

    for path in held:  # Last: only once the rest has worked.
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    return reference


def run_clean_out():
    """Nightly (hooks.py scheduler_events "daily_long"): delete the rejected
    applications whose time is up. Each one is its own transaction, so one
    failure does not stop the rest; the error log gets the reference only."""
    done = 0
    for row in due():
        rule = rules.KEEP_RULE_TEXT["talent" if cint(row.talent_pool) else "rejected"]
        try:
            delete_application(row.name, rule)
            frappe.db.commit()
            done += 1
        except Exception as exc:  # noqa: BLE001 (keep going; logged without personal data)
            frappe.db.rollback()
            frappe.log_error(title="Clean-out: application not deleted",
                             message=f"{row.reference}: {type(exc).__name__}")
            frappe.db.commit()
    return done


def deletion_log(limit=100):
    """Newest deletions first: when, reference, why, who."""
    from recruitment_dashboard.hiring.applicants import _full_names, _iso

    rows = frappe.get_all(EVENT, filters={"event": DELETED},
                          fields=["creation", "reference_number", "detail", "user"],
                          order_by="creation desc", limit=limit)
    names = _full_names([r.user for r in rows if r.user])
    return [{"at": _iso(r.creation), "reference": r.reference_number, "why": r.detail,
             "who": names.get(r.user) or r.user if r.user else "Automatic clean-out"} for r in rows]
