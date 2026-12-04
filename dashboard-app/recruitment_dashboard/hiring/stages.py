"""Stage moves for the HR screen (phase 3, checkpoint 5).

Rules live in hiring/rules.py (STAGE_MOVES and friends) and are checked here,
on the server, for every move: a button hidden on screen is refused just the
same if someone calls the method directly. Every move is recorded in the
applicant's history (who, when, from, to, reason) without personal details.

The applicant row is locked (SELECT ... FOR UPDATE) for the whole move, and
the screen sends the stage it was showing: if someone else moved the
applicant in the meantime, the move is refused with "please refresh".
"""

import frappe
from frappe.utils import now_datetime

from recruitment_dashboard.hiring import rules

DOCTYPE = "Job Applicant"
BACK = "back"   # On hold -> the stage before it
UNDO = "undo"   # Rejected -> the stage before it (HR Admin only)


def current_stage(name, lock=False):
    rows = frappe.db.sql(
        "select coalesce(nullif(hr_stage, ''), 'New') from `tabJob Applicant` where name = %(name)s"
        + (" for update" if lock else ""),
        {"name": name},
    )
    if not rows:
        raise frappe.DoesNotExistError("Application not found.")
    return rows[0][0]


def stage_before(name, stage):
    """The stage the applicant was in before it entered `stage` (last move into it).
    Undoing a rejection made from On hold returns to On hold."""
    rows = frappe.get_all("Hiring Event", filters={"applicant": name, "event": "Stage changed", "to_stage": stage},
                          fields=["from_stage"], order_by="creation desc", limit=1)
    previous = rows[0].from_stage if rows else None
    allowed = rules.RETURNABLE_STAGES + (("On hold",) if stage == "Rejected" else ())
    return previous if previous in allowed else "Under review"


def set_stage(name, from_stage, to_stage, user=None, reason=None, detail=None):
    """Write the stage, keep HRMS's own status in step, record the move."""
    frappe.db.set_value(DOCTYPE, name, {
        "hr_stage": to_stage,
        "hr_stage_since": now_datetime(),
        "status": rules.HRMS_STATUS[to_stage],
    }, update_modified=False)
    event = {"doctype": "Hiring Event", "applicant": name, "event": "Stage changed",
             "from_stage": from_stage, "to_stage": to_stage, "user": user or frappe.session.user}
    if reason:
        event["reason"] = reason
    if detail:
        event["detail"] = detail[:140]
    frappe.get_doc(event).insert(ignore_permissions=True)


def options(name, roles):
    """What the stage card may show for this user: buttons and their targets."""
    stage = frappe.db.get_value(DOCTYPE, name, "hr_stage") or "New"
    moves = list(rules.allowed_moves(stage, roles))
    out = {"stage": stage, "moves": moves, "back_to": None, "undo_to": None,
           "can_schedule": stage in rules.SCHEDULABLE_STAGES and rules.has_any(roles, rules.SCHEDULE_ROLES),
           "reasons": list(rules.REJECT_REASONS),
           # Moves that can send the standard email (tick box in the dialog).
           "email_moves": [m for m in moves if m in ("Shortlisted", "Rejected", "Offer sent")]}
    if stage == "On hold" and rules.has_any(roles, rules.STAGE_ROLES):
        out["back_to"] = stage_before(name, "On hold")
    if stage == "Rejected" and rules.has_any(roles, rules.UNDO_REJECT_ROLES):
        out["undo_to"] = stage_before(name, "Rejected")
    # What a move would do to open interviews (shown in the confirmation box).
    from recruitment_dashboard.hiring import interviews

    done, ahead = interviews.open_split(name)
    out["interviews_done"] = len(done)
    out["interviews_ahead"] = len(ahead)
    out["interviews_restorable"] = interviews.restorable_count(name) if stage == "Rejected" else 0
    return out


def move(name, target, roles, expected=None, reason=None, details=None, send_email=False):
    """Move one applicant. Raises PermissionError (role) or ValidationError (rule).

    send_email: HR ticked "send the standard email" (Shortlist, Reject, Offer
    sent; checkpoint 6). The "not selected" email waits 2 hours and is
    withdrawn if the rejection is undone in that time (hiring/notify.py)."""
    from recruitment_dashboard.hiring import notify

    if not rules.has_any(roles, rules.STAGE_ROLES):
        raise frappe.PermissionError("Not permitted.")
    stage = current_stage(name, lock=True)
    if expected and expected != stage:
        frappe.throw("This application was changed by someone else. Please refresh the page.", frappe.ValidationError)
    details = (details or "").strip()

    if target == BACK:
        if stage != "On hold":
            frappe.throw("This move is not allowed from this stage.", frappe.ValidationError)
        if details:  # The dialog asks for an optional note; keep it (review 2026-12-04).
            error = _check_text(details)
            if error:
                frappe.throw(error, frappe.ValidationError)
        to_stage = stage_before(name, "On hold")
        set_stage(name, stage, to_stage, reason=details or None, detail="back from On hold")
        return to_stage

    if target == UNDO:
        if stage != "Rejected":
            frappe.throw("This move is not allowed from this stage.", frappe.ValidationError)
        if not rules.has_any(roles, rules.UNDO_REJECT_ROLES):
            raise frappe.PermissionError("Only HR Admin can undo a rejection.")
        if not details:
            frappe.throw("Please give a reason for undoing the rejection.", frappe.ValidationError)
        error = _check_text(details)
        if error:
            frappe.throw(error, frappe.ValidationError)
        to_stage = stage_before(name, "Rejected")
        set_stage(name, stage, to_stage, reason=details, detail="rejection undone")
        notify.withdraw_held(name)
        from recruitment_dashboard.hiring import interviews

        interviews.restore_after_undo(name)
        return to_stage

    if target not in rules.allowed_moves(stage, roles):
        frappe.throw("This move is not allowed from this stage.", frappe.ValidationError)

    if target == "Rejected":
        error = rules.check_reason(reason, details)
        if error:
            frappe.throw(error, frappe.ValidationError)
        text = reason + (f": {details}" if details else "")
        set_stage(name, stage, target, reason=text)
        after_move(name, target, send_email=send_email)
        if send_email:
            notify.send_for_stage(name, target)
        return target

    if details:
        error = _check_text(details)
        if error:
            frappe.throw(error, frappe.ValidationError)
    set_stage(name, stage, target, reason=details or None)
    after_move(name, target, send_email=send_email)
    if send_email:
        notify.send_for_stage(name, target)
    return target


def _check_text(text):
    if len(text) > rules.MAX_REASON_DETAILS:
        return f"Please keep it under {rules.MAX_REASON_DETAILS} characters."
    if rules.PHONE_LIKE.search(text):
        return "Please do not write phone numbers here."
    return None


def after_move(name, to_stage, send_email=False):
    """Open interviews after a move (review 2026-12-04): Rejected cancels only
    the ones still ahead (messages held 2 hours); Selected closes the ones
    that took place as cleared and cancels the ones ahead. Other moves leave
    them alone (On hold keeps them live)."""
    if to_stage in ("Rejected", "Selected"):
        from recruitment_dashboard.hiring import interviews

        interviews.close_for_stage(name, to_stage, tell_candidate=send_email if to_stage == "Rejected" else True)
