"""Standard emails to applicants (phase 3, checkpoint 6).

Each email goes to the applicant's own address only and contains just the
reference number, the job title and what happens next: never other personal
details, salary, the rejection reason or documents. Each one is recorded in
the applicant's history ("Email sent: Shortlisted"), without the address.

Decisions 2026-12-03: English only; "Application received" is sent when the
application reaches the dashboard; "Not selected" waits 2 hours and is
withdrawn if the rejection is undone; emails say "please do not reply" and
give HR's contact address (HIRING_CONTACT_EMAIL, set per server in .env).

Interview invitations are in hiring/interviews.py and use the same footer.
"""

import os
from datetime import timedelta

import frappe
from frappe.utils import escape_html, now_datetime

DOCTYPE = "Job Applicant"
REJECTION_HOLD = timedelta(hours=2)

# kind -> (history label, subject, paragraphs). {job} and {ref} are filled in.
TEMPLATES = {
    "received": (
        "Application received",
        "Application received: {job} ({ref})",
        ("Thank you for applying for the post of {job} at Sequoia.",
         "We have received your application. Your reference number is {ref}. "
         "Please keep it, and quote it if you contact us.",
         "We will contact you by email if your application is shortlisted."),
    ),
    "shortlisted": (
        "Shortlisted",
        "Your application has been shortlisted: {job} ({ref})",
        ("Good news: your application for the post of {job} (reference {ref}) has been shortlisted.",
         "We will email you the interview details soon."),
    ),
    "not_selected": (
        "Not selected",
        "Your application for {job} ({ref})",
        ("Thank you for your interest in the post of {job} at Sequoia (reference {ref}).",
         "After careful review, we will not be taking your application further at this time.",
         "We wish you every success."),
    ),
    "offer": (
        "Offer",
        "Offer for the post of {job} ({ref})",
        ("We are pleased to let you know that we would like to offer you the post of {job} (reference {ref}).",
         "A member of our HR team will contact you shortly with the details."),
    ),
    "already_applied": (
        "Applied again",
        "You have already applied for {job} ({ref})",
        ("We received another application from this email address for the post of {job}.",
         "You had already applied for this post. Your reference number is {ref}.",
         "We keep one application per person for each post, so the new one has not been added. "
         "There is no need to apply again."),
    ),
}
TALENT_POOL_LINE = ("As you agreed when you applied, we will keep your application on file for "
                    "24 months and may contact you about other suitable posts.")

# Emails HR can choose to send with a stage button, by target stage.
STAGE_EMAILS = {"Shortlisted": "shortlisted", "Rejected": "not_selected", "Offer sent": "offer"}


def contact_address():
    return os.environ.get("HIRING_CONTACT_EMAIL", "").strip() or "hr@example.test"


def sender():
    return (frappe.db.get_value("Email Account", {"default_outgoing": 1, "enable_outgoing": 1}, "email_id")
            or "hiring@example.test")


def footer_html():
    contact = escape_html(contact_address())
    return ("<p style='color:#555;font-size:13px'>Please do not reply to this email. If you have a question, "
            f"write to <a href='mailto:{contact}'>{contact}</a> and quote your reference number. "
            "Please do not send personal documents by email.</p>"
            "<p style='color:#555;font-size:13px'>Sequoia HR</p>")


def _job_title(row):
    title = frappe.db.get_value("Job Opening", row.job_title, "job_title") if row.job_title else None
    return title or row.designation or row.job_title or "the post you applied for"


def build(kind, reference, job, talent_pool=False):
    """(history label, subject, html) for one email. Pure apart from the footer."""
    label, subject, paragraphs = TEMPLATES[kind]
    values = {"job": job, "ref": reference}
    lines = [p.format(**values) for p in paragraphs]
    if kind == "not_selected" and talent_pool:
        lines.insert(2, TALENT_POOL_LINE)
    html = "".join(f"<p>{escape_html(line)}</p>" for line in lines) + footer_html()
    return label, subject.format(**values), html


def send(name, kind, reference=None, user=None, send_after=None):
    """Queue one standard email to the applicant and record it in the history."""
    row = frappe.db.get_value(DOCTYPE, name, ["email_id", "reference_number", "job_title", "designation",
                                              "talent_pool_consent"], as_dict=True)
    if not row or not row.email_id:
        return None
    label, subject, html = build(kind, reference or row.reference_number, _job_title(row),
                                 talent_pool=bool(row.talent_pool_consent))
    queue = frappe.sendmail(
        recipients=[row.email_id],
        sender=sender(),
        subject=subject,
        message=html,
        reference_doctype=DOCTYPE,
        reference_name=name,
        delayed=True,
        send_after=send_after,
    )
    held = send_after is not None
    _event(name, "Email held" if held else "Email sent",
           label + (f" (sends at {send_after.strftime('%H:%M')} unless undone)" if held else ""), user)
    if not held:
        flush_soon()
    return queue


def send_for_stage(name, to_stage, user=None):
    """Standard email for a stage button (when HR ticked the box)."""
    kind = STAGE_EMAILS.get(to_stage)
    if not kind:
        return None
    if kind == "not_selected":
        return send(name, kind, user=user, send_after=now_datetime() + REJECTION_HOLD)
    return send(name, kind, user=user)


def withdraw_held(name, user=None):
    """Undo of a rejection: the waiting "Not selected" email is deleted before it goes."""
    rows = frappe.get_all("Email Queue", filters={"reference_doctype": DOCTYPE, "reference_name": name,
                          "status": "Not Sent", "send_after": [">", now_datetime()]}, pluck="name")
    # Email Queue.on_trash refuses anyone but Administrator, so the row and its
    # recipient rows are removed directly. Email Queue has no "Cancelled" status;
    # only rows that have not been sent and are still waiting are touched.
    for queue in rows:
        frappe.db.delete("Email Queue Recipient", {"parent": queue})
        frappe.db.delete("Email Queue", {"name": queue, "status": "Not Sent"})
    if rows:
        _event(name, "Email withdrawn", "Not selected (rejection undone)", user)
    return len(rows)


def _event(name, event, detail, user=None):
    frappe.get_doc({"doctype": "Hiring Event", "applicant": name, "event": event, "detail": detail[:140],
                    "user": user or frappe.session.user}).insert(ignore_permissions=True)


def flush_soon():
    """Send queued emails right after this request commits, instead of waiting
    for Frappe's 4-minute email run (frappe.email.queue.flush)."""
    frappe.enqueue("frappe.email.queue.flush", queue="short", enqueue_after_commit=True,
                   job_id=f"hiring-email-flush-{frappe.local.site}", deduplicate=True)
