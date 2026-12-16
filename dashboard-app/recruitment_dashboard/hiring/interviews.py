"""Interviews for the HR screen (phase 3, checkpoint 5).

Built on HRMS's own Interview, Interview Round and Interview Feedback
(HRMS 15.64.10, unchanged). Our extra fields on Interview (type, place,
cancelled, reminders, calendar sequence) come from our app's Custom Field
fixtures. HRMS's own reminder and reschedule emails are not used: they send
the applicant's internal ID and every address in one email.

Who may do what is in hiring/rules.py and is checked by hiring/api.py:
HR Admin and HR Manager schedule, change, cancel and decide; anyone on an
interview's panel (the Interviewer, HR, the Boss) gives feedback for it; the
Interviewer sees a candidate only while they have an interview with them and
for INTERVIEWER_ACCESS_DAYS after the last one.

Emails contain only the reference, job role, round, date, time, type and
place: never the applicant's name, contact details or documents. Each person
gets their own email and calendar file, so no one sees another's address.
Every HR Admin who is not on the panel gets a plain notice (no calendar file,
no reminders) when an interview is scheduled, changed or cancelled, by anyone,
themselves included (manager, 2026-12-10).
"""

import math
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe.utils import add_days, cint, escape_html, get_datetime, get_url, getdate, now_datetime

from recruitment_dashboard.hiring import applicants, ics, rules, stages

DOCTYPE = "Interview"
FEEDBACK = "Interview Feedback"
SYSTEM_USER = "Administrator"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


# --- small helpers ----------------------------------------------------------------

def _time(value):
    """DB Time (timedelta or str) -> datetime.time."""
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds())
        return time(seconds // 3600, (seconds % 3600) // 60)
    if isinstance(value, time):
        return value
    return datetime.strptime(str(value)[:5], "%H:%M").time()


def starts_at(doc):
    return datetime.combine(getdate(doc.scheduled_on), _time(doc.from_time))


def ends_at(doc):
    return datetime.combine(getdate(doc.scheduled_on), _time(doc.to_time))


def _aware(naive):
    return naive.replace(tzinfo=ZoneInfo(frappe.utils.get_system_timezone()))


def _hm(value):
    return _time(value).strftime("%H:%M")


def _applicant(name):
    row = frappe.db.get_value(applicants.DOCTYPE, name, ["name", "reference_number", "applicant_name", "job_title",
                              "designation", "job_category", "email_id", "hr_stage"], as_dict=True)
    if not row:
        raise frappe.DoesNotExistError("Application not found.")
    title = frappe.db.get_value("Job Opening", row.job_title, "job_title") if row.job_title else None
    row.job_label = title or row.designation or row.job_title or ""
    row.stage = row.hr_stage or "New"
    return row


def panel_users():
    """Enabled users who may sit on a panel: (user, full name, role label)."""
    # Hiring Director is read too, only so a Director is labelled "Director".
    rows = frappe.get_all("Has Role", filters={"parenttype": "User",
                                               "role": ["in", list(rules.PANEL_ROLES) + [rules.DIRECTOR]]},
                          fields=["parent", "role"])
    roles = {}
    for r in rows:
        roles.setdefault(r.parent, set()).add(r.role)
    roles = {user: found for user, found in roles.items() if found & rules.PANEL_ROLES}
    users = frappe.get_all("User", filters={"name": ["in", list(roles) or [""]], "enabled": 1},
                           fields=["name", "full_name"], order_by="full_name")
    return [{"user": u.name, "name": u.full_name or u.name, "role": rules.role_label(roles[u.name])} for u in users]


def panel(doc):
    return [row.interviewer for row in doc.interview_details if row.interviewer]


def get(name):
    if not isinstance(name, str) or not frappe.db.exists(DOCTYPE, name):
        raise frappe.DoesNotExistError("Interview not found.")
    doc = frappe.get_doc(DOCTYPE, name)
    if not str(frappe.db.get_value(applicants.DOCTYPE, doc.job_applicant, "reference_number") or "").startswith("SQF-"):
        raise frappe.DoesNotExistError("Interview not found.")
    return doc


def is_open(doc):
    """Scheduled, not cancelled, not decided yet."""
    return doc.docstatus == 0 and not cint(doc.hr_cancelled)


def open_interviews(name):
    return [frappe.get_doc(DOCTYPE, n) for n in frappe.get_all(
        DOCTYPE, filters={"job_applicant": name, "docstatus": 0, "hr_cancelled": 0}, pluck="name")]


def stage_of(name):
    return frappe.db.get_value(applicants.DOCTYPE, name, "hr_stage") or "New"


def is_live(doc, stage=None):
    """Open, and the applicant is still in a stage where interviews go ahead
    (Interview or On hold). Otherwise it is shown as closed."""
    return is_open(doc) and (stage or stage_of(doc.job_applicant)) in rules.INTERVIEW_STAGES


def has_started(doc, now=None):
    return starts_at(doc) <= (now or now_datetime())


def open_split(name, now=None):
    """(open interviews that have started, open interviews still ahead)."""
    docs = open_interviews(name)
    now = now or now_datetime()
    return [d for d in docs if has_started(d, now)], [d for d in docs if not has_started(d, now)]


# --- checking the schedule form ----------------------------------------------------

def _clean(data, applicant):
    """Validate the schedule/change form. Returns clean values or throws."""
    def fail(message):
        frappe.throw(message, frappe.ValidationError)

    day = str(data.get("date") or "")
    start = str(data.get("start") or "")
    end = str(data.get("end") or "")
    if not _DATE.match(day):
        fail("Choose a date.")
    try:
        when = date.fromisoformat(day)
    except ValueError:
        fail("Choose a valid date.")
    today = getdate(now_datetime())
    if when < today:
        fail("The date is in the past.")
    if when > add_days(today, 366):
        fail("The date is more than a year away.")
    if not _TIME.match(start) or not _TIME.match(end):
        fail("Choose a start and end time.")
    if end <= start:
        fail("The end time must be after the start time.")

    round_name = data.get("round")
    if round_name not in rules.rounds_for_category(applicant.job_category):
        fail("Choose one of the rounds offered for this job.")
    mode = data.get("mode") or "In person"
    if mode not in rules.INTERVIEW_MODES:
        fail("Choose the interview type.")
    place = str(data.get("place") or "").strip()
    if len(place) > rules.MAX_PLACE_LENGTH or "\n" in place or "\r" in place:
        fail(f"Please keep the place or link to one line under {rules.MAX_PLACE_LENGTH} characters.")

    panel_list = data.get("interviewers") or []
    if isinstance(panel_list, str):
        panel_list = frappe.parse_json(panel_list) if panel_list.startswith("[") else [panel_list]
    panel_list = list(dict.fromkeys(str(u) for u in panel_list if u))
    allowed = {u["user"] for u in panel_users()}
    if not panel_list:
        fail("Choose at least one interviewer.")
    if len(panel_list) > rules.MAX_PANEL:
        fail(f"Choose at most {rules.MAX_PANEL} interviewers.")
    if any(u not in allowed for u in panel_list):
        fail("Choose interviewers from the list.")

    return {
        "scheduled_on": day, "from_time": start + ":00", "to_time": end + ":00",
        "interview_round": round_name, "hr_mode": mode, "hr_place": place,
        "hr_remind_day": 1 if str(data.get("remind_day")) in ("1", "true", "True") else 0,
        "hr_remind_hour": 1 if str(data.get("remind_hour")) in ("1", "true", "True") else 0,
        "panel": panel_list,
        "send_invite": str(data.get("send_invite", "1")) in ("1", "true", "True"),
    }


def _detail(doc):
    return f"{doc.interview_round}, {getdate(doc.scheduled_on).strftime('%d %b')} {_hm(doc.from_time)}"


def _event(name, event, detail=None, user=None):
    frappe.get_doc({"doctype": "Hiring Event", "applicant": name, "event": event, "detail": (detail or "")[:140] or None,
                    "user": user or frappe.session.user}).insert(ignore_permissions=True)


def _not_started(values):
    """Refuse a start time that has already passed (review 2026-12-07: an
    interview booked for earlier today emailed an invitation for a time gone)."""
    start = get_datetime(f"{values['scheduled_on']} {values['from_time']}")
    if start <= now_datetime():
        frappe.throw("The start time has already passed. Choose a later time.", frappe.ValidationError)


def _invite_covers_reminders(doc):
    """An invitation sent inside a reminder's window counts as that reminder
    (review 2026-12-08: an interview booked 30 minutes ahead sent everyone the
    invitation and then, seconds later, the 1-hour reminder)."""
    left = starts_at(doc) - now_datetime()
    for key, _flag, done in REMINDER_FIELDS:
        if left <= timedelta(minutes=rules.REMINDERS[key]):
            doc.db_set(done, 1, update_modified=False)


# --- schedule, change, cancel, decide ---------------------------------------------

def schedule(name, data):
    """New interview for an applicant who is Shortlisted or in Interview."""
    applicant = _applicant(name)
    stage = stages.current_stage(name, lock=True)
    if stage not in rules.SCHEDULABLE_STAGES:
        frappe.throw("Interviews can be scheduled for shortlisted candidates only.", frappe.ValidationError)
    values = _clean(data, applicant)
    _not_started(values)
    if frappe.db.exists(DOCTYPE, {"job_applicant": name, "interview_round": values["interview_round"],
                                  "docstatus": ["<", 2], "hr_cancelled": 0, "status": ["!=", "Rejected"]}):
        frappe.throw("This candidate already has this round. Change that interview instead.", frappe.ValidationError)
    doc = frappe.get_doc({
        "doctype": DOCTYPE,
        "job_applicant": name,
        "job_opening": applicant.job_title,
        "interview_round": values["interview_round"],
        "scheduled_on": values["scheduled_on"],
        "from_time": values["from_time"],
        "to_time": values["to_time"],
        "status": "Pending",
        "hr_mode": values["hr_mode"],
        "hr_place": values["hr_place"],
        "hr_remind_day": values["hr_remind_day"],
        "hr_remind_hour": values["hr_remind_hour"],
        "hr_sequence": 0,
        "interview_details": [{"interviewer": u} for u in values["panel"]],
    })
    doc.insert(ignore_permissions=True)
    if stage == "Shortlisted":
        stages.set_stage(name, stage, "Interview", detail="first interview scheduled")
    _event(name, "Interview scheduled", _detail(doc))
    if values["send_invite"]:
        _invite_covers_reminders(doc)
        send_calendar(doc, "REQUEST", recipients=everyone(doc))
    notify_hr(doc, "scheduled")
    return doc


def change(doc, data):
    if not is_live(doc):
        frappe.throw("This interview can no longer be changed.", frappe.ValidationError)
    applicant = _applicant(doc.job_applicant)
    data = dict(data)
    data.setdefault("round", doc.interview_round)
    values = _clean(data, applicant)
    if values["interview_round"] != doc.interview_round:
        frappe.throw("The round cannot be changed. Cancel this interview and schedule a new one.", frappe.ValidationError)
    before = set(panel(doc))
    moved = (str(getdate(doc.scheduled_on)) != values["scheduled_on"] or _hm(doc.from_time) != values["from_time"][:5]
             or _hm(doc.to_time) != values["to_time"][:5])
    if moved:
        _not_started(values)
    doc.update({k: values[k] for k in ("hr_mode", "hr_place", "hr_remind_day", "hr_remind_hour")})
    doc.hr_sequence = cint(doc.hr_sequence) + 1
    if moved:
        doc.hr_reminded_day = 0
        doc.hr_reminded_hour = 0
    doc.set("interview_details", [{"interviewer": u} for u in values["panel"]])
    doc.save(ignore_permissions=True)
    if moved:
        # HRMS marks the date and times "set only once" and moves them with
        # db_set in its own reschedule_interview; we do the same (without its
        # email, which names the applicant and puts every address in one email).
        doc.db_set({k: values[k] for k in ("scheduled_on", "from_time", "to_time")})
        doc.reload()
    _event(doc.job_applicant, "Interview changed", _detail(doc))
    if values["send_invite"]:
        removed = sorted(before - set(values["panel"]))
        if removed:
            send_calendar(doc, "CANCEL", recipients=[(u, "interviewer") for u in removed])
        if moved:
            _invite_covers_reminders(doc)
        send_calendar(doc, "REQUEST", recipients=everyone(doc))
    notify_hr(doc, "changed")
    return doc


def cancel(doc, note=None, why=None, hold=False, tell_candidate=True):
    """Cancel an open interview and send the calendar cancellations.

    why: "rejected" or "selected" when a stage move cancels it ("" when HR
    cancels it by hand); an undone rejection restores the "rejected" ones.
    hold: messages wait REJECTION_HOLD (2 hours, as the "not selected"
    email), unless the interview starts within that time; then they go now
    so nobody turns up. tell_candidate: False when HR unticked "send email"."""
    from recruitment_dashboard.hiring import notify

    if not is_open(doc):
        frappe.throw("This interview can no longer be cancelled.", frappe.ValidationError)
    now = now_datetime()
    doc.hr_cancelled = 1
    doc.hr_cancel_reason = why or None
    doc.hr_cancelled_at = now
    doc.hr_sequence = cint(doc.hr_sequence) + 1
    doc.save(ignore_permissions=True)
    _event(doc.job_applicant, "Interview cancelled", _detail(doc) + (f" ({note})" if note else ""))
    send_after = None
    if hold and starts_at(doc) - now > notify.REJECTION_HOLD:
        send_after = now + notify.REJECTION_HOLD
    recipients = [r for r in everyone(doc) if tell_candidate or r[1] != "candidate"]
    send_calendar(doc, "CANCEL", recipients=recipients, send_after=send_after,
                  candidate_intro=CANDIDATE_NOT_NEEDED if why == "selected" else None)
    # Held like the others after a rejection, so an undo withdraws it too.
    notify_hr(doc, "cancelled", send_after=send_after)
    return doc


CANDIDATE_NOT_NEEDED = "This interview is no longer needed. We will contact you about the next steps."


def close_for_stage(name, to_stage, tell_candidate=True):
    """Open interviews after a stage move (review 2026-12-04).

    Rejected: interviews still ahead are cancelled; the panel and (if HR
    ticked "send email") the candidate are told after 2 hours, so an undo in
    that time sends nothing. Interviews that already took place stay as they
    are, with their feedback (shown as closed while the applicant is Rejected).
    Selected: interviews that took place are closed as cleared; the ones
    ahead are cancelled and everyone is told now."""
    done, ahead = open_split(name)
    if to_stage == "Rejected":
        for doc in ahead:
            cancel(doc, note="applicant rejected", why="rejected", hold=True, tell_candidate=tell_candidate)
    elif to_stage == "Selected":
        for doc in done:
            doc.status = "Cleared"
            doc.flags.ignore_permissions = True
            doc.submit()
            frappe.local.message_log = []
            _event(name, "Interview decided", f"{doc.interview_round}: Cleared (candidate selected)")
        for doc in ahead:
            cancel(doc, note="candidate selected", why="selected", tell_candidate=tell_candidate)


def restorable_count(name):
    """Interviews an undone rejection would bring back (still ahead)."""
    now = now_datetime()
    return sum(1 for n in frappe.get_all(DOCTYPE, filters={"job_applicant": name, "docstatus": 0, "hr_cancelled": 1,
                                                          "hr_cancel_reason": "rejected"}, pluck="name")
               if not has_started(frappe.get_doc(DOCTYPE, n), now))


def restore_after_undo(name):
    """An undone rejection brings back the interviews it cancelled that are
    still ahead. Cancellation messages still waiting are withdrawn; whoever
    was already told gets a fresh invitation."""
    now = now_datetime()
    restored = 0
    for doc_name in frappe.get_all(DOCTYPE, filters={"job_applicant": name, "docstatus": 0, "hr_cancelled": 1,
                                                     "hr_cancel_reason": "rejected"}, pluck="name"):
        doc = frappe.get_doc(DOCTYPE, doc_name)
        if has_started(doc, now):
            continue
        cancelled_at = get_datetime(doc.hr_cancelled_at) if doc.hr_cancelled_at else now
        waiting = frappe.get_all("Email Queue", filters={"reference_doctype": DOCTYPE, "reference_name": doc.name,
                                 "status": "Not Sent", "send_after": [">", now]}, pluck="name")
        for queue in waiting:
            frappe.db.delete("Email Queue Recipient", {"parent": queue})
            frappe.db.delete("Email Queue", {"name": queue, "status": "Not Sent"})
        told = set(frappe.db.sql(
            """select r.recipient from `tabEmail Queue` q join `tabEmail Queue Recipient` r on r.parent = q.name
               where q.reference_doctype = %(dt)s and q.reference_name = %(name)s and q.creation >= %(at)s""",
            {"dt": DOCTYPE, "name": doc.name, "at": cancelled_at}, pluck=True))
        doc.hr_cancelled = 0
        doc.hr_cancel_reason = None
        doc.hr_cancelled_at = None
        doc.hr_sequence = cint(doc.hr_sequence) + 1
        doc.save(ignore_permissions=True)
        _event(name, "Interview restored", _detail(doc) + " (rejection undone)")
        again = [r for r in everyone(doc) if r[0] in told]
        if again:
            send_calendar(doc, "REQUEST", recipients=again, restored=True)
        notify_hr(doc, "going ahead", only=told)
        restored += 1
    return restored


DECISIONS = {"select": ("Cleared", "Selected"), "next": ("Cleared", "Next round"), "reject": ("Rejected", "Rejected")}


def decide(doc, decision, roles, reason=None, details=None, send_email=False):
    """After the interview: Select, Next round or Reject (HR Admin, HR Manager)."""
    if decision not in DECISIONS:
        frappe.throw("Choose Select, Next round or Reject.", frappe.ValidationError)
    if not is_open(doc):
        frappe.throw("This interview has already been decided or cancelled.", frappe.ValidationError)
    # Agreed 2026-12-08: from the start time, not just the interview day.
    if not has_started(doc):
        frappe.throw("You can decide once the interview has started.", frappe.ValidationError)
    name = doc.job_applicant
    stage = stages.current_stage(name, lock=True)
    if stage not in rules.INTERVIEW_STAGES:
        frappe.throw("The candidate is no longer in the Interview stage. Please refresh.", frappe.ValidationError)
    if decision == "reject":
        reason = reason or "Did not clear the interview"
        error = rules.check_reason(reason, details)
        if error:
            frappe.throw(error, frappe.ValidationError)
    status, label = DECISIONS[decision]
    doc.status = status
    doc.flags.ignore_permissions = True
    doc.submit()
    # HRMS's on_submit adds a Desk pop-up message naming the applicant; it is
    # meant for Desk, so it is not passed on to our screen.
    frappe.local.message_log = []
    _event(name, "Interview decided", f"{doc.interview_round}: {label}")
    if decision == "select":
        if stage == "Interview":
            stages.move(name, "Selected", roles, expected=stage)
        else:  # On hold: the interview decision moves the candidate on.
            stages.set_stage(name, stage, "Selected", detail="selected at interview")
            stages.after_move(name, "Selected")
    elif decision == "reject":
        stages.move(name, "Rejected", roles, expected=stage, reason=reason, details=details,
                    send_email=send_email)
    return label


# --- feedback -------------------------------------------------------------------------

def skills_for(round_name):
    return [r.skill for r in frappe.get_all("Expected Skill Set", filters={"parent": round_name,
                                            "parenttype": "Interview Round"}, fields=["skill", "idx"], order_by="idx")]


def feedback_given(doc, user):
    return bool(frappe.db.exists(FEEDBACK, {"interview": doc.name, "interviewer": user, "docstatus": 1}))


def can_give_feedback(doc, user):
    return is_live(doc) and user in panel(doc) and has_started(doc) and not feedback_given(doc, user)


def give_feedback(doc, user, ratings, result, comments):
    if user not in panel(doc):
        raise frappe.PermissionError("You are not on this interview's panel.")
    if not is_live(doc):
        frappe.throw("This interview has already been decided or cancelled.", frappe.ValidationError)
    # Agreed 2026-12-08: no scores before the interview has started.
    if not has_started(doc):
        frappe.throw(f"You can send feedback once the interview has started ({_hm(doc.from_time)}).", frappe.ValidationError)
    # Two quick sends (two tabs, a double click) must not both save
    # (review 2026-12-04): lock the interview, then check with a locking read,
    # which sees feedback the other request has just committed.
    frappe.db.sql("select name from `tabInterview` where name = %(n)s for update", {"n": doc.name})
    if frappe.db.sql("""select name from `tabInterview Feedback`
                        where interview = %(i)s and interviewer = %(u)s and docstatus = 1 for update""",
                     {"i": doc.name, "u": user}):
        frappe.throw("You have already sent feedback for this interview.", frappe.ValidationError)
    if isinstance(ratings, str):
        ratings = frappe.parse_json(ratings)
    if not isinstance(ratings, dict):
        frappe.throw("Rate every skill from 1 to 5.", frappe.ValidationError)
    skills = skills_for(doc.interview_round)
    if set(ratings) != set(skills):
        frappe.throw("Rate every skill from 1 to 5.", frappe.ValidationError)
    values = {skill: rules.check_rating(ratings[skill]) for skill in skills}
    if any(v is None for v in values.values()):
        frappe.throw("Rate every skill from 1 to 5.", frappe.ValidationError)
    if result not in ("Cleared", "Rejected"):
        frappe.throw("Choose Recommend or Do not recommend.", frappe.ValidationError)
    comments = (comments or "").strip()
    if len(comments) > rules.MAX_FEEDBACK_LENGTH:
        frappe.throw(f"Please keep comments under {rules.MAX_FEEDBACK_LENGTH} characters.", frappe.ValidationError)
    if rules.PHONE_LIKE.search(comments):
        frappe.throw("Please do not write phone numbers here.", frappe.ValidationError)
    feedback = frappe.get_doc({
        "doctype": FEEDBACK,
        "interview": doc.name,
        "interview_round": doc.interview_round,
        "job_applicant": doc.job_applicant,
        "interviewer": user,
        "result": result,
        "feedback": comments,
        # HRMS stores a star rating as a fraction of 5 (3 stars = 0.6).
        "skill_assessment": [{"skill": s, "rating": values[s] / 5} for s in skills],
    })
    feedback.flags.ignore_permissions = True
    feedback.insert()
    feedback.submit()
    frappe.local.message_log = []
    _event(doc.job_applicant, "Interview feedback given", doc.interview_round, user=user)
    return feedback


# --- what the screens show ----------------------------------------------------------

def _feedback_rows(names):
    rows = frappe.get_all(FEEDBACK, filters={"interview": ["in", names or [""]], "docstatus": 1},
                          fields=["name", "interview", "interviewer", "result", "average_rating", "feedback"])
    # Score out of 5 from the skill ratings themselves: HRMS keeps only two
    # decimals of the average (0.73), which showed 4, 3, 4 as 3.6 instead of
    # 3.7 (review 2026-12-08).
    skills = frappe.get_all("Skill Assessment", filters={"parenttype": FEEDBACK, "parent": ["in", [r.name for r in rows] or [""]]},
                            fields=["parent", "rating"])
    ratings = {}
    for skill in skills:
        ratings.setdefault(skill.parent, []).append(skill.rating or 0)
    out = {}
    for r in rows:
        given = ratings.get(r.name)
        r.score = sum(given) / len(given) * 5 if given else (r.average_rating or 0) * 5
        out.setdefault(r.interview, []).append(r)
    return out


def one_decimal(value):
    """Round to one decimal, halves up (3.65 -> 3.7), as people expect."""
    return math.floor(value * 10 + 0.5 + 1e-9) / 10


def _tab(doc, given, now, stage=None):
    if cint(doc.hr_cancelled) or doc.docstatus != 0:
        return "past"
    if stage and stage not in rules.INTERVIEW_STAGES:
        return "past"  # Closed: the candidate has moved on (Rejected, Selected...).
    panel_size = len(panel(doc))
    if panel_size and given >= panel_size:
        return "decision"
    if ends_at(doc) < now:
        return "feedback"
    return "upcoming"


def row(doc, feedback, names, applicant_row, user=None, with_comments=False):
    given = feedback.get(doc.name, [])
    recommend = sum(1 for f in given if f.result == "Cleared")
    average = one_decimal(sum(f.score for f in given) / len(given)) if given else None
    now = now_datetime()
    out = {
        "interview": doc.name,
        "reference": applicant_row.reference_number,
        "applicant_name": applicant_row.applicant_name,
        "job_title": applicant_row.job_label,
        "round": doc.interview_round,
        "mode": doc.hr_mode or "In person",
        "place": doc.hr_place or "",
        "date": str(getdate(doc.scheduled_on)),
        "start": _hm(doc.from_time),
        "end": _hm(doc.to_time),
        "interviewers": [names.get(u) or "Former user" for u in panel(doc)],
        "panel": panel(doc),
        "feedback_count": len(given),
        "recommend_count": recommend,
        "average_rating": average,
        "decided": doc.docstatus == 1,
        "tab": _tab(doc, len(given), now, applicant_row.stage),
        "reminders": [k for k, f in (("1 day before", "hr_remind_day"), ("1 hour before", "hr_remind_hour")) if cint(doc.get(f))],
    }
    out["status"] = ("Cancelled" if cint(doc.hr_cancelled) else
                     {"Cleared": "Cleared", "Rejected": "Not cleared"}.get(doc.status) if doc.docstatus == 1 else
                     f"Closed (candidate {applicant_row.stage})" if out["tab"] == "past" else
                     {"upcoming": "Scheduled", "feedback": "Waiting for feedback", "decision": "Waiting for decision"}[out["tab"]])
    if user:
        out["feedback_given"] = any(f.interviewer == user for f in given)
        out["can_give_feedback"] = can_give_feedback(doc, user)
    if with_comments:
        out["feedback"] = [{"by": names.get(f.interviewer) or "Former user", "result": f.result,
                            "rating": one_decimal(f.score), "comments": f.feedback or ""} for f in given]
    return out


def _rows(docs, user=None, with_comments=False):
    if not docs:
        return []
    feedback = _feedback_rows([d.name for d in docs])
    users = [u for d in docs for u in panel(d)]
    names = applicants._full_names(users)
    people = {}
    for d in docs:
        if d.job_applicant not in people:
            people[d.job_applicant] = _applicant(d.job_applicant)
    return [row(d, feedback, names, people[d.job_applicant], user, with_comments) for d in docs]


def _docs(filters, order="scheduled_on asc, from_time asc", limit=500):
    names = frappe.get_all(DOCTYPE, filters=filters, pluck="name", order_by=order, limit=limit)
    docs = [frappe.get_doc(DOCTYPE, n) for n in names]
    return [d for d in docs if str(frappe.db.get_value(applicants.DOCTYPE, d.job_applicant, "reference_number") or "").startswith("SQF-")]


def hr_lists():
    """Interviews screen for HR Admin and HR Manager."""
    today = getdate(now_datetime())
    active = _docs({"docstatus": 0, "hr_cancelled": 0})
    past = _docs({"scheduled_on": [">=", add_days(today, -90)]}, order="scheduled_on desc, from_time desc", limit=300)
    past = [d for d in past if not is_open(d)]
    rows = _rows(active, user=frappe.session.user, with_comments=True) + _rows(past, user=frappe.session.user)
    tabs = {"upcoming": [], "feedback": [], "decision": [], "past": []}
    for r in rows:
        tabs[r["tab"]].append(r)
    week_end = add_days(today, 6 - today.weekday())
    this_week = sum(1 for r in tabs["upcoming"] if getdate(r["date"]) <= week_end)
    return {"tabs": tabs, "counts": {k: len(v) for k, v in tabs.items()}, "this_week": this_week}


def access_until(user, name):
    """Last day this Interviewer may see this candidate, or None."""
    last = frappe.db.sql(
        """select max(i.scheduled_on) from `tabInterview` i
           join `tabInterview Detail` d on d.parent = i.name and d.parenttype = 'Interview'
           where i.job_applicant = %(name)s and d.interviewer = %(user)s and i.hr_cancelled = 0""",
        {"name": name, "user": user},
    )[0][0]
    if not last:
        return None
    until = add_days(getdate(last), rules.INTERVIEWER_ACCESS_DAYS)
    return until if until >= getdate(now_datetime()) else None


def interviewer_list(user):
    """"My interviews": the user's interviews whose candidate they may still see."""
    names = frappe.db.sql(
        """select distinct i.name from `tabInterview` i
           join `tabInterview Detail` d on d.parent = i.name and d.parenttype = 'Interview'
           where d.interviewer = %(user)s and i.hr_cancelled = 0
           order by i.scheduled_on desc, i.from_time desc limit 300""",
        {"user": user}, pluck=True,
    )
    docs = [frappe.get_doc(DOCTYPE, n) for n in names]
    docs = [d for d in docs if access_until(user, d.job_applicant)]
    rows = _rows(docs, user=user)
    for r, d in zip(rows, docs):
        r["access_until"] = str(access_until(user, d.job_applicant))
        r.pop("panel", None)
    today = str(getdate(now_datetime()))
    upcoming = sorted([r for r in rows if r["date"] >= today and not r["decided"]], key=lambda r: (r["date"], r["start"]))
    past = [r for r in rows if r not in upcoming]
    return {"upcoming": upcoming, "past": past}


def applicant_interviews(name, roles):
    """Interviews block on the applicant page (HR Admin, HR Manager, Auditor)."""
    docs = _docs({"job_applicant": name}, order="scheduled_on desc, from_time desc", limit=50)
    can_manage = rules.has_any(roles, rules.SCHEDULE_ROLES)
    # The Auditor sees that interviews happened, not what the panel wrote.
    rows = _rows(docs, user=frappe.session.user, with_comments=can_manage)
    for r, d in zip(rows, docs):
        r["can_change"] = can_manage and is_live(d)
        r["can_decide"] = rules.has_any(roles, rules.DECIDE_ROLES) and is_live(d) and has_started(d)
        if not can_manage:
            r.pop("panel", None)
    return rows


def candidate_view(name, user, roles):
    """The limited candidate page (applicant-interviewer mockup) for a panel member."""
    is_hr = rules.has_any(roles, rules.SCHEDULE_ROLES)
    until = access_until(user, name)
    if not is_hr and not until:
        raise frappe.PermissionError("Not permitted.")
    from recruitment_dashboard.hiring import documents

    doc = frappe.get_doc(applicants.DOCTYPE, name)
    a = _applicant(name)
    quals = sorted(
        [q for q in doc.get("qualifications") or [] if q.level not in rules.INTERVIEWER_HIDDEN_LEVELS],
        key=lambda q: (applicants.LEVEL_ORDER.index(q.level) if q.level in applicants.LEVEL_ORDER else 99, q.idx),
    )
    levels = {q.level for q in doc.get("qualifications") or []}
    mine = _docs({"job_applicant": name, "hr_cancelled": 0}, order="scheduled_on desc, from_time desc", limit=50)
    mine = [d for d in mine if user in panel(d)]
    # The panel sees each other's ratings and comments (agreed 2026-12-04: no
    # "independent opinion" rule), for interviews they sit on only.
    rows = _rows(mine, user=user, with_comments=True)
    for r, d in zip(rows, mine):
        r["skills"] = skills_for(d.interview_round)
        r.pop("panel", None)
    docs = [d for d in documents.document_rows(name) if d["slot"] in rules.INTERVIEWER_SLOTS]
    return {
        "reference": a.reference_number,
        "applicant_name": a.applicant_name,
        "job_title": a.job_label,
        "experience_months": cint(doc.get("total_experience_months")),
        "is_fresher": bool(doc.get("is_fresher")),
        "ctet": "ctet" in levels,
        "bed": "bed" in levels,
        "qualifications": [{"level": applicants.LEVEL_LABELS.get(q.level, q.level), "qualification": q.qualification,
                            "board": q.board_institute_university, "year": q.passing_year or None,
                            "result": q.percentage_grade} for q in quals],
        "experience": [{"designation": e.designation, "organization": e.organization, "from_month": e.from_month,
                        "to_month": None if e.current else e.to_month, "current": bool(e.current)}
                       for e in doc.get("experiences") or []],
        "documents": docs,
        "interviews": rows,
        "access_until": str(until) if until else None,
        "is_hr": is_hr,
    }


def can_open_interviewer_document(user, name, slot):
    return slot in rules.INTERVIEWER_SLOTS and bool(access_until(user, name))


# --- emails and calendar files -------------------------------------------------------

def everyone(doc):
    """(email, kind) for the candidate and each panel member."""
    out = []
    candidate = frappe.db.get_value(applicants.DOCTYPE, doc.job_applicant, "email_id")
    if candidate:
        out.append((candidate, "candidate"))
    for user in panel(doc):
        email = frappe.db.get_value("User", user, "email") or user
        out.append((email, "interviewer"))
    return out


def _sender():
    return frappe.db.get_value("Email Account", {"default_outgoing": 1, "enable_outgoing": 1}, "email_id") or "hiring@example.test"


def _lines(doc, applicant_row):
    day = getdate(doc.scheduled_on).strftime("%A %d %B %Y")
    return [
        ("Reference", applicant_row.reference_number),
        ("Job role", applicant_row.job_label),
        ("Round", doc.interview_round),
        ("Date", day),
        ("Time", f"{_hm(doc.from_time)} to {_hm(doc.to_time)} (India time)"),
        ("Type", doc.hr_mode or "In person"),
        ("Place or link", doc.hr_place or "To be confirmed"),
    ]


def _body(intro, lines, link=None):
    rows = "".join(f"<tr><td style='padding:2px 12px 2px 0;color:#555'>{escape_html(k)}</td>"
                   f"<td style='padding:2px 0'>{escape_html(str(v))}</td></tr>" for k, v in lines)
    html = f"<p>{escape_html(intro)}</p><table>{rows}</table>"
    if link:
        html += f"<p><a href='{escape_html(link)}'>Open in Sequoia HR</a></p>"
    from recruitment_dashboard.hiring import notify

    return html + notify.footer_html()


def send_calendar(doc, method, recipients, send_after=None, candidate_intro=None, restored=False):
    """One email with its own .ics per recipient (REQUEST = new or changed, CANCEL).
    send_after: hold the emails until then (a cancellation after a rejection).
    restored: the interview is back after an undone rejection."""
    a = _applicant(doc.job_applicant)
    lines = _lines(doc, a)
    sender = _sender()
    start, end = _aware(starts_at(doc)), _aware(ends_at(doc))
    stamp = _aware(now_datetime())
    uid = f"{doc.name}@{frappe.local.site}"
    summary = f"Interview: {a.job_label} ({a.reference_number})"
    description = "\n".join(f"{k}: {v}" for k, v in lines)
    changed = cint(doc.hr_sequence) > 0
    word = "cancelled" if method == "CANCEL" else ("going ahead" if restored else "changed" if changed else "scheduled")
    count = {"candidate": 0, "interviewer": 0}
    for email, kind in recipients:
        calendar = ics.build(uid=uid, sequence=cint(doc.hr_sequence), method=method, start=start, end=end,
                             stamp=stamp, summary=summary, description=description,
                             location=doc.hr_place or doc.hr_mode or "", organizer=sender, attendee=email)
        if kind == "candidate":
            intro = candidate_intro or {
                "scheduled": "Your interview has been scheduled.",
                "changed": "Your interview has been changed. The new details are below.",
                "going ahead": "Please ignore our earlier cancellation: your interview is going ahead as planned.",
                "cancelled": "Your interview has been cancelled. We will contact you if a new time is arranged."}[word]
            link = None
        else:
            intro = {"scheduled": "You have been added to an interview panel.",
                     "changed": "An interview you are on has been changed.",
                     "going ahead": "Please ignore the earlier cancellation: this interview is going ahead as planned.",
                     "cancelled": "An interview you were on has been cancelled."}[word]
            link = None if method == "CANCEL" else get_url(f"/hiring/interviews/{a.reference_number}")
        frappe.sendmail(
            recipients=[email],
            sender=sender,
            subject=f"Interview {word}: {a.job_label} ({a.reference_number})",
            message=_body(intro, lines, link),
            attachments=[{"fname": "interview.ics" if method == "REQUEST" else "interview-cancelled.ics",
                          "fcontent": calendar}],
            reference_doctype=DOCTYPE,
            reference_name=doc.name,
            delayed=True,
            send_after=send_after,
        )
        count[kind] += 1
    if any(count.values()):
        held = f" (sends at {send_after.strftime('%H:%M')} unless undone)" if send_after else ""
        _event(doc.job_applicant, "Interview invitation sent",
               f"{word}: candidate {count['candidate']}, interviewers {count['interviewer']}{held}")
        if not send_after:
            _flush_soon()


def _flush_soon():
    from recruitment_dashboard.hiring import notify

    notify.flush_soon()


HR_NOTICE = {
    "scheduled": "An interview has been scheduled.",
    "changed": "An interview has been changed. The new details are below.",
    "cancelled": "An interview has been cancelled.",
    "going ahead": "An interview that was cancelled is going ahead as planned.",
}


def hr_recipients(doc):
    """Email addresses of every enabled HR Admin who is not on this
    interview's panel (people on the panel already get the invitation)."""
    on_panel = set(panel(doc))
    users = frappe.get_all("Has Role", filters={"parenttype": "User", "role": rules.ADMIN}, pluck="parent")
    rows = frappe.get_all("User", filters={"name": ["in", users or [""]], "enabled": 1},
                          fields=["name", "email"], order_by="name")
    return [r.email or r.name for r in rows
            if r.name not in on_panel and r.name not in (SYSTEM_USER, "Guest")]


def notify_hr(doc, word, send_after=None, only=None):
    """The HR notice (manager, 2026-12-10): one plain email per HR Admin not
    on the panel, with the same details as the invitation and a link to the
    applicant. Sent even when HR unticked "send invitation", since it is for
    HR, not the candidate. only: send just to these addresses (an undone
    rejection tells only those who heard about the cancellation)."""
    recipients = hr_recipients(doc)
    if only is not None:
        recipients = [email for email in recipients if email in only]
    if not recipients:
        return 0
    a = _applicant(doc.job_applicant)
    lines = _lines(doc, a)
    link = get_url(f"/hiring/applications/{a.reference_number}")
    for email in recipients:
        frappe.sendmail(
            recipients=[email],
            sender=_sender(),
            subject=f"HR notice: interview {word}: {a.job_label} ({a.reference_number})",
            message=_body(HR_NOTICE[word], lines, link),
            reference_doctype=DOCTYPE,
            reference_name=doc.name,
            delayed=True,
            send_after=send_after,
        )
    held = f" (sends at {send_after.strftime('%H:%M')} unless undone)" if send_after else ""
    _event(doc.job_applicant, "Interview invitation sent", f"{word}: HR notice {len(recipients)}{held}")
    if not send_after:
        _flush_soon()
    return len(recipients)


REMINDER_FIELDS = (("day", "hr_remind_day", "hr_reminded_day"), ("hour", "hr_remind_hour", "hr_reminded_hour"))


def reminder_when(key, start, now):
    """Words for the reminder: "today at 15:00", "tomorrow at 15:00",
    "in about an hour (15:00)" or "in 30 minutes (15:00)". The day reminder
    used to say "tomorrow" even for an interview later the same day (review
    2026-12-04); the hour one said "about an hour" when 30 minutes were left
    (review 2026-12-08)."""
    at = start.strftime("%H:%M")
    if key == "hour":
        minutes = max(1, round((start - now).total_seconds() / 60))
        if minutes >= 55:
            return f"in about an hour ({at})"
        return f"in {minutes} minute{'' if minutes == 1 else 's'} ({at})"
    day = (getdate(start) - getdate(now)).days
    return f"today at {at}" if day <= 0 else f"tomorrow at {at}" if day == 1 else f"on {start.strftime('%d %b')} at {at}"


def send_reminders():
    """Scheduler job (every 5 minutes): reminders 1 day and/or 1 hour before."""
    now = now_datetime()
    sent = 0
    for doc in _docs({"docstatus": 0, "hr_cancelled": 0, "scheduled_on": ["between", [getdate(now), add_days(getdate(now), 2)]]}):
        start = starts_at(doc)
        if start <= now or not is_live(doc):
            continue
        due = {key: cint(doc.get(flag)) and not cint(doc.get(done)) and start - now <= timedelta(minutes=rules.REMINDERS[key])
               for key, flag, done in REMINDER_FIELDS}
        # Review 2026-12-04: one reminder when both are due (less than an hour
        # to go): the hour one; the day one is then marked as done unsent.
        if due["hour"] and due["day"]:
            frappe.db.set_value(DOCTYPE, doc.name, "hr_reminded_day", 1, update_modified=False)
            due["day"] = False
        for key, _flag, done in REMINDER_FIELDS:
            if not due[key]:
                continue
            a = _applicant(doc.job_applicant)
            lines = _lines(doc, a)
            when = reminder_when(key, start, now)
            for email, kind in everyone(doc):
                frappe.sendmail(recipients=[email], sender=_sender(),
                                subject=f"Reminder: interview {when} ({a.reference_number})",
                                message=_body(f"Reminder: an interview is coming up {when}.", lines),
                                reference_doctype=DOCTYPE, reference_name=doc.name, delayed=True)
            frappe.db.set_value(DOCTYPE, doc.name, done, 1, update_modified=False)
            sent += 1
    if sent:
        frappe.db.commit()
        frappe.enqueue("frappe.email.queue.flush", queue="short")
    return sent
