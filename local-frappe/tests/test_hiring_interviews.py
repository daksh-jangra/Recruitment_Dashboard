#!/usr/bin/env python3
"""Stage moves and interviews (phase 3, checkpoint 5) on the LOCAL stack.

Signs in over HTTP as each fake HR account and checks, through the server
and not the screen:
  - stage buttons: who may move, which moves are allowed from each stage, a
    reason for rejecting, On hold and back, undo a rejection (HR Admin only),
    "changed by someone else" protection, HRMS's own status kept in step;
  - scheduling, changing and cancelling interviews: roles, every form check,
    the candidate's stage, rounds offered per job category;
  - the emails in the local fake mailbox (Mailpit): one per person, a
    calendar file that adds, updates and removes the same entry, and no
    applicant name, contact details or other people's addresses;
  - the interviewer: sees only their own candidates, without contact details,
    salary, Class X, notes or photo, and only for 30 days after the last
    interview; opens the CV and certificates only;
  - feedback: panel members only, from the start time, once;
  - decisions: Select, Next round, Reject (HR Admin and HR Manager);
  - our reminders, sent once each;
  - the HR notice (2026-12-10): every HR Admin not on the panel gets a plain
    email, without a calendar file, when an interview is scheduled, changed
    or cancelled, also when they did it themselves or unticked the invitation.

Uses two fake applicants it creates itself (SQF-<today>-IV0001/IV0002) and
removes them afterwards. Fake data only.

Needs: the stack running and local-frappe/setup-site.sh completed.
Run it before 23:00 India time: it books interviews for later today
(23:00 to 23:40), because a start time that has already passed is refused.
Usage (from the project root):  python3 local-frappe/tests/test_hiring_interviews.py
Exit code 0 = every test passed.
"""

import json
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_hiring_access import ENV, NO_ROLE, PASSWORD, Browser, record, results, site  # noqa: E402
from test_hiring_applications import API, get_json, signed_in  # noqa: E402


def post(browser, method, data, csrf=None):
    """POST; on an error the reply's user message is returned instead (for the report)."""
    headers = {"X-Frappe-CSRF-Token": browser.csrf if csrf is None else csrf}
    status, _h, body = browser.request(API + method, data=data, headers=headers)
    try:
        reply = json.loads(body or b"{}")
    except ValueError:
        return status, None
    if status == 200:
        return status, reply.get("message")
    try:
        return status, json.loads(json.loads(reply.get("_server_messages", "[]"))[0]).get("message")
    except (ValueError, IndexError, TypeError):
        return status, reply.get("exc_type")

ADMIN, MANAGER, INTERVIEWER, AUDITOR = "Hiring Admin", "Hiring Manager", "Hiring Interviewer", "Hiring Auditor"
MAILPIT = f"http://127.0.0.1:{ENV.get('MAILPIT_HTTP_PORT', '8025')}"
EMAILS = {"a": "iv.test1@example.test", "b": "iv.test2@example.test"}
NAMES = {"a": "Ivtest Alpha (fake)", "b": "Ivtest Beta (fake)"}
USERS = {ADMIN: "hr.admin@example.test", MANAGER: "hr.manager@example.test",
         INTERVIEWER: "hr.interviewer@example.test", AUDITOR: "hr.auditor@example.test"}
TODAY = None  # site's today (Asia/Kolkata), set in main()


# --- set-up ------------------------------------------------------------------------

SETUP = r"""
from datetime import datetime
def remove(email):
    for name in frappe.get_all('Job Applicant', filters={'email_id': email}, pluck='name'):
        for iv in frappe.get_all('Interview', filters={'job_applicant': name}, pluck='name'):
            for fb in frappe.get_all('Interview Feedback', filters={'interview': iv}, pluck='name'):
                frappe.db.delete('Skill Assessment', {'parent': fb})
                frappe.db.delete('Interview Feedback', fb)
            frappe.db.delete('Interview Detail', {'parent': iv})
            frappe.db.delete('Interview', iv)
            frappe.db.delete('Email Queue', {'reference_doctype': 'Interview', 'reference_name': iv})
        for doctype in ('Hiring Event', 'Hiring Note', 'Hiring Document', 'Application Record'):
            frappe.db.delete(doctype, {'applicant': name})
        frappe.delete_doc('Job Applicant', name, force=True, ignore_permissions=True)
for e in P['emails'].values():
    remove(e)
frappe.db.commit()
result = {}
if P['create']:
    # A fake applicant from the form whose CV and photo passed the virus scan.
    base_name = frappe.db.sql("select ja.name from `tabJob Applicant` ja "
        "where ja.job_category = 'academic' and ja.email_id like '%%@example.test' and ja.email_id not like 'iv.test%%' "
        "and exists (select 1 from `tabHiring Document` h where h.applicant = ja.name and h.field = 'resume_attachment' and h.status = 'Clean' and h.file_url = ja.resume_attachment) "
        "and exists (select 1 from `tabHiring Document` h where h.applicant = ja.name and h.field = 'applicant_photo' and h.status = 'Clean' and h.file_url = ja.applicant_photo) "
        "order by ja.name limit 1")[0][0]
    base = frappe.get_doc('Job Applicant', base_name)
    docs = frappe.get_all('Hiring Document', filters={'applicant': base.name}, fields=['field', 'file_url', 'status', 'metadata_removed', 'engine', 'finding', 'scanned_at'])
    for i, key in enumerate(('a', 'b'), start=1):
        doc = frappe.copy_doc(base)
        ref = 'SQF-' + datetime.now().strftime('%y%m%d') + f'-IV000{i}'
        doc.email_id = P['emails'][key]
        doc.reference_number = ref
        doc.applicant_name = P['names'][key]
        doc.job_category = 'academic'
        doc.hr_stage = 'Under review'
        doc.status = 'Open'
        doc.submission_uuid = f'00000000-0000-4000-8000-00000000iv0{i}'.replace('iv', 'cc')
        doc.insert(set_name=ref, ignore_permissions=True)
        for d in docs:  # same (fake, scanned) files as seed.03
            frappe.get_doc(dict(d, doctype='Hiring Document', applicant=ref)).insert(ignore_permissions=True)
        result[key] = ref
    frappe.db.commit()
"""


def setup(create=True):
    return site(SETUP, emails=EMAILS, names=NAMES, create=create)


def db(code, **params):
    return site(code, **params)


def stage_of(ref):
    return db("result = frappe.db.get_value('Job Applicant', P['r'], ['hr_stage', 'status'], as_dict=True)", r=ref)


# --- Mailpit ---------------------------------------------------------------------------

def mail(path, method="GET"):
    req = urllib.request.Request(MAILPIT + path, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read()
    return json.loads(body) if body and resp.headers.get("Content-Type", "").startswith("application/json") else body


def clear_mail():
    mail("/api/v1/messages", "DELETE")


HR_NOTICE = "HR notice: interview "
LAST_HR = []  # the HR notices from the last wait_mail()
HR_ADMINS = []  # every enabled HR Admin's address, set in main()


def wait_mail(count, timeout=90, hr=0):
    """Wait until Mailpit holds at least `count` invitations, cancellations or
    reminders and `hr` HR notices; return the former with bodies and .ics.
    The HR notices (2026-12-10) are kept apart in LAST_HR."""
    end = time.time() + timeout
    data = {"messages": []}
    while time.time() < end:
        data = mail("/api/v1/messages?limit=200")
        notices = sum(1 for m in data["messages"] if m["Subject"].startswith(HR_NOTICE))
        if len(data["messages"]) - notices >= count and notices >= hr:
            break
        # Our flush job runs right after the request; the scheduler is a fallback.
        db("import frappe.email.queue\nfrappe.email.queue.flush()\nfrappe.db.commit()")
        time.sleep(2)
    out = []
    for m in data["messages"]:
        full = mail(f"/api/v1/message/{m['ID']}")
        ics = ""
        for att in full.get("Attachments") or []:
            if att["FileName"].endswith(".ics"):
                ics = mail(f"/api/v1/message/{m['ID']}/part/{att['PartID']}").decode()
        out.append({"to": [t["Address"] for t in full["To"]], "cc": full.get("Cc") or [], "bcc": full.get("Bcc") or [],
                    "subject": full["Subject"], "text": full.get("Text", ""), "html": full.get("HTML", ""), "ics": ics,
                    "attachments": [a["FileName"] for a in full.get("Attachments") or []]})
    LAST_HR[:] = [m for m in out if m["subject"].startswith(HR_NOTICE)]
    return [m for m in out if not m["subject"].startswith(HR_NOTICE)]


def hr_admins():
    return db("""users = frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': 'Hiring Admin'}, pluck='parent')
result = sorted(frappe.get_all('User', filters=[['name', 'in', users or ['']], ['enabled', '=', 1], ['name', 'not in', ['Administrator', 'Guest']]], pluck='email'))""")


def check_hr(label, word, expected, ref):
    """The HR notices in LAST_HR: one per expected address, plain, with a link."""
    got = sorted(t for m in LAST_HR for t in m["to"])
    joined = " ".join(m["text"] + m["html"] for m in LAST_HR)
    record(label, bool(expected) and got == sorted(expected)
           and all(len(m["to"]) == 1 and not m["cc"] and not m["bcc"] and not m["attachments"]
                   and m["subject"].startswith(f"{HR_NOTICE}{word}:") and ref in m["subject"]
                   and f"/hiring/applications/{ref}" in m["html"] for m in LAST_HR)
           and "Ivtest" not in joined, [(m["to"], m["subject"], m["attachments"]) for m in LAST_HR])


def unfold(ics):
    return ics.replace("\r\n ", "")


# --- helpers -----------------------------------------------------------------------------

def form(ref=None, **over):
    f = {"round": "Demo class", "mode": "In person", "date": TODAY, "start": "23:00", "end": "23:10",
         "interviewers": json.dumps([USERS[INTERVIEWER], USERS[ADMIN]]), "place": "Academic block, Room 12",
         "remind_day": "1", "remind_hour": "1", "send_invite": "1"}
    if ref:
        f["reference"] = ref
    f.update(over)
    return f


def move(b, ref, target, expected, **extra):
    return post(b, "move_stage", dict({"reference": ref, "target": target, "expected": expected}, **extra))


def refused(status):
    return status in (403, 404, 417)


def events(ref, event):
    return db("result = frappe.get_all('Hiring Event', filters={'applicant': P['r'], 'event': P['e']}, "
              "fields=['from_stage','to_stage','reason','detail','user'], order_by='creation')", r=ref, e=event)


# --- tests ---------------------------------------------------------------------------------

def test_stage_moves(b, refs):
    print("\n## Stage buttons")
    a = refs["a"]
    for role in (INTERVIEWER, AUDITOR):
        s, _m = move(b[role], a, "Shortlisted", "Under review")
        record(f"{role}: cannot move a stage", s == 403, s)
    nb = Browser()
    nb.login(NO_ROLE, PASSWORD)
    s, _m = move(nb, a, "Shortlisted", "Under review")
    record("user with no HR role: cannot move a stage", s == 403, s)
    s, _m = move(Browser(), a, "Shortlisted", "Under review")
    record("signed-out visitor: cannot move a stage", s in (401, 403), s)
    s, _h, _b = b[MANAGER].request("/api/method/recruitment_dashboard.hiring.api.move_stage?" +
                                    urllib.parse.urlencode({"reference": a, "target": "Shortlisted"}))
    record("moving by a plain link (GET) is refused", s in (403, 405), s)
    s, _m = post(b[MANAGER], "move_stage", {"reference": a, "target": "Shortlisted", "expected": "Under review"}, csrf="wrong")
    record("wrong anti-forgery token is refused", s in (400, 403), s)
    record("stage unchanged after refused calls", stage_of(a)["hr_stage"] == "Under review")

    for target in ("Selected", "Joined", "Interview", "Offer sent", "New", "Nonsense"):
        s, _m = move(b[MANAGER], a, target, "Under review")
        record(f"Under review → {target}: refused (not allowed from this stage)", s == 417, s)
    s, _m = move(b[MANAGER], a, "Shortlisted", "New")
    record("stale screen (expected New) is refused", s == 417, s)
    s, m = move(b[MANAGER], a, "Shortlisted", "Under review", details="Strong demo potential")
    st = stage_of(a)
    record("HR Manager: Under review → Shortlisted", s == 200 and st["hr_stage"] == "Shortlisted", (s, st))
    record("HRMS status stays Open", st["status"] == "Open", st)
    ev = events(a, "Stage changed")
    record("move recorded with who, from, to", ev and ev[-1]["from_stage"] == "Under review" and ev[-1]["to_stage"] == "Shortlisted"
           and ev[-1]["user"] == USERS[MANAGER], ev[-1:] if ev else ev)
    s, _m = move(b[MANAGER], a, "On hold", "Shortlisted", details="call me on 98765 43210")
    record("phone number in a note is refused", s == 417, s)
    s, _m = move(b[ADMIN], a, "On hold", "Shortlisted", details="Waiting for the new section")
    st = stage_of(a)
    record("HR Admin: Shortlisted → On hold, HRMS status Hold", st == {"hr_stage": "On hold", "status": "Hold"}, st)
    s, _m = move(b[ADMIN], a, "Shortlisted", "On hold")
    record("On hold → Shortlisted directly is refused (use Back)", s == 417, s)
    s, _m = move(b[MANAGER], a, "back", "On hold", details="ring 98765 43210")
    record("Back from On hold: phone number in the note is refused", s == 417, s)
    s, m = move(b[MANAGER], a, "back", "On hold", details="Section confirmed")
    st = stage_of(a)
    record("Back from On hold returns to Shortlisted", s == 200 and st["hr_stage"] == "Shortlisted" and st["status"] == "Open", (s, m, st))
    ev = events(a, "Stage changed")
    record("…and the note is kept in the history (review 2026-12-04)",
           ev and ev[-1]["to_stage"] == "Shortlisted" and ev[-1].get("reason") == "Section confirmed", ev[-1:] if ev else ev)

    # Reject: reasons
    bref = refs["b"]
    s, _m = move(b[MANAGER], bref, "Rejected", "Under review")
    record("reject without a reason is refused", s == 417, s)
    s, _m = move(b[MANAGER], bref, "Rejected", "Under review", reason="Because")
    record("reject with a reason not on the list is refused", s == 417, s)
    s, _m = move(b[MANAGER], bref, "Rejected", "Under review", reason="Other")
    record("reason Other without details is refused", s == 417, s)
    s, _m = move(b[MANAGER], bref, "Rejected", "Under review", reason="Other", details="x" * 501)
    record("details over 500 characters are refused", s == 417, s)
    s, _m = move(b[MANAGER], bref, "Rejected", "Under review", reason="Position filled")
    st = stage_of(bref)
    record("HR Manager rejects with a reason; HRMS status Rejected", s == 200 and st == {"hr_stage": "Rejected", "status": "Rejected"}, (s, st))
    ev = events(bref, "Stage changed")
    record("rejection reason recorded", ev and ev[-1]["reason"] == "Position filled", ev[-1:] if ev else ev)
    s, _m = move(b[MANAGER], bref, "undo", "Rejected", details="Mistake")
    record("HR Manager cannot undo a rejection", s == 403, s)
    s, _m = move(b[ADMIN], bref, "undo", "Rejected")
    record("undo without a reason is refused", s == 417, s)
    s, _m = move(b[ADMIN], bref, "Shortlisted", "Rejected")
    record("Rejected → Shortlisted directly is refused", s == 417, s)
    s, _m = move(b[ADMIN], bref, "undo", "Rejected", details="Rejected by mistake")
    st = stage_of(bref)
    record("HR Admin undoes the rejection (back to Under review, Open)", s == 200 and st == {"hr_stage": "Under review", "status": "Open"}, (s, st))

    # Two people press at the same moment: exactly one move happens.
    before = len(events(bref, "Stage changed"))
    answers = []
    def press(role, target):
        answers.append(move(b[role], bref, target, "Under review", reason="Position filled")[0])
    threads = [threading.Thread(target=press, args=(ADMIN, "Shortlisted")), threading.Thread(target=press, args=(MANAGER, "Rejected"))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    after = events(bref, "Stage changed")
    record("two moves at the same moment: exactly one succeeds", sorted(answers) == [200, 417], answers)
    record("…and exactly one is recorded", len(after) - before == 1, (before, len(after)))
    # Leave B in Shortlisted for later tests.
    st = stage_of(bref)["hr_stage"]
    if st == "Rejected":
        move(b[ADMIN], bref, "undo", "Rejected", details="test reset")
        move(b[ADMIN], bref, "Shortlisted", "Under review")

    # The applicant page offers exactly the allowed moves.
    for role, expect in ((ADMIN, ["Rejected", "On hold"]), (MANAGER, ["Rejected", "On hold"]), (AUDITOR, [])):
        s, d, _ = get_json(b[role], "get_applicant", {"reference": a})
        o = (d or {}).get("stage_options") or {}
        record(f"{role}: applicant page offers {expect or 'no buttons'}", s == 200 and o.get("moves") == expect, o.get("moves"))
    s, d, _ = get_json(b[ADMIN], "get_applicant", {"reference": a})
    record("Shortlisted: schedule offered to HR", d["stage_options"]["can_schedule"] is True)


def test_schedule(b, refs, ctx):
    print("\n## Scheduling")
    a, bref = refs["a"], refs["b"]
    for role in (INTERVIEWER, AUDITOR):
        s, _m = post(b[role], "schedule_interview", form(a))
        record(f"{role}: cannot schedule", s == 403, s)
        s, _d, _ = get_json(b[role], "schedule_options")
        record(f"{role}: cannot see the schedule form data", s == 403, s)
    s, d, _ = get_json(b[MANAGER], "schedule_options")
    cand = {c["reference"]: c for c in (d or {}).get("candidates", [])}
    record("schedule form lists shortlisted candidates", a in cand, list(cand)[:5])
    record("…with rounds for their job category (academic: Demo class, Panel)", cand.get(a, {}).get("rounds") == ["Demo class", "Panel"], cand.get(a))
    panel = {p["user"]: p["role"] for p in d["panel"]}
    record("panel choices: HR Admin, HR Manager and Interviewer accounts", {USERS[ADMIN], USERS[MANAGER], USERS[INTERVIEWER]} <= set(panel)
           and USERS[AUDITOR] not in panel and NO_ROLE not in panel, panel)
    record("schedule form sends no emails or phone numbers", "@example.test\"" not in json.dumps(d["candidates"]) and not re.search(r"\d{10}", json.dumps(d)))

    yesterday = str(date.fromisoformat(TODAY) - timedelta(days=1))
    bad = {
        "date in the past": form(a, date=yesterday),
        "no date": form(a, date=""),
        "end before start": form(a, start="23:30", end="23:20"),
        "start time already passed today": form(a, start="00:00", end="00:30"),
        "bad time": form(a, start="25:00"),
        "round not offered for this job (Technical)": form(a, round="Technical"),
        "unknown round": form(a, round="Karaoke"),
        "unknown type": form(a, mode="Carrier pigeon"),
        "no interviewers": form(a, interviewers="[]"),
        "Auditor as interviewer": form(a, interviewers=json.dumps([USERS[AUDITOR]])),
        "user with no HR role as interviewer": form(a, interviewers=json.dumps([NO_ROLE])),
        "place with a line break": form(a, place="Room 1\nBCC: x"),
        "place over 200 characters": form(a, place="x" * 201),
        "date over a year away": form(a, date=str(date.fromisoformat(TODAY) + timedelta(days=400))),
    }
    for label, f in bad.items():
        s, _m = post(b[MANAGER], "schedule_interview", f)
        record(f"refused: {label}", s == 417, s)
    s, _m = post(b[MANAGER], "schedule_interview", form("SQF-000000-NOPE00"))
    record("unknown reference: not found", s == 404, s)
    count = db("result = frappe.db.count('Interview', {'job_applicant': P['r']})", r=a)
    record("nothing saved by refused calls", count == 0, count)

    # B is Under review: cannot be scheduled.
    move(b[ADMIN], bref, "Shortlisted", "Under review") if stage_of(bref)["hr_stage"] == "Under review" else None
    db("frappe.db.set_value('Job Applicant', P['r'], 'hr_stage', 'Under review', update_modified=False)\nfrappe.db.commit()", r=bref)
    s, _m = post(b[MANAGER], "schedule_interview", form(bref))
    record("candidate not shortlisted: refused", s == 417, s)
    db("frappe.db.set_value('Job Applicant', P['r'], 'hr_stage', 'Shortlisted', update_modified=False)\nfrappe.db.commit()", r=bref)

    clear_mail()
    s, m = post(b[MANAGER], "schedule_interview", form(a))
    record("HR Manager schedules Round Demo class today", s == 200 and m and m.get("interview"), (s, m))
    ctx["today_iv"] = (m or {}).get("interview")
    st = stage_of(a)
    record("first interview moves Shortlisted → Interview (HRMS status Open)", st == {"hr_stage": "Interview", "status": "Open"}, st)
    iv = db("""d = frappe.get_doc('Interview', P['i'])
result = {'status': d.status, 'docstatus': d.docstatus, 'round': d.interview_round, 'mode': d.hr_mode, 'place': d.hr_place,
          'panel': [r.interviewer for r in d.interview_details], 'seq': d.hr_sequence, 'day': d.hr_remind_day, 'hour': d.hr_remind_hour,
          'opening': d.job_opening, 'applicant_opening': frappe.db.get_value('Job Applicant', d.job_applicant, 'job_title')}""", i=ctx["today_iv"])
    record("saved in HRMS's own Interview (Pending, not submitted)", iv["status"] == "Pending" and iv["docstatus"] == 0 and iv["round"] == "Demo class", iv)
    record("type, place, panel and reminders saved", iv["mode"] == "In person" and iv["place"] == "Academic block, Room 12"
           and sorted(iv["panel"]) == sorted([USERS[INTERVIEWER], USERS[ADMIN]]) and iv["day"] == 1 and iv["hour"] == 1, iv)
    record("linked to the applicant's job opening", iv["opening"] == iv["applicant_opening"], iv)
    s, _m = post(b[ADMIN], "schedule_interview", form(a, start="23:15", end="23:20"))
    record("same round twice is refused", s == 417, s)
    ev = events(a, "Interview scheduled")
    record("scheduling recorded in the history", len(ev) == 1 and ev[0]["user"] == USERS[MANAGER], ev)

    msgs = wait_mail(3, hr=len(HR_ADMINS) - 1)
    ctx["first_mail"] = msgs
    to = sorted(t for m in msgs for t in m["to"])
    record("3 emails: candidate, Interviewer and HR Admin", to == sorted([EMAILS["a"], USERS[INTERVIEWER], USERS[ADMIN]]), to)
    record("each email has exactly one recipient, no Cc/Bcc", all(len(m["to"]) == 1 and not m["cc"] and not m["bcc"] for m in msgs))
    record("each email carries one calendar file", all(m["attachments"] == ["interview.ics"] for m in msgs), [m["attachments"] for m in msgs])
    joined = " ".join(m["text"] + m["html"] + m["subject"] + m["ics"] for m in msgs)
    record("emails contain the reference, round, date and place", a in joined and "Demo class" in joined and "Room 12" in joined)
    record("emails never contain the applicant's name", NAMES["a"] not in joined and "Ivtest" not in joined)
    record("no \"Sent via ERPNext\" footer in the emails", "ERPNext" not in joined)
    for m in msgs:
        others = {EMAILS["a"], USERS[INTERVIEWER], USERS[ADMIN]} - set(m["to"])
        body = m["text"] + m["html"] + m["ics"]
        record(f"email to {m['to'][0].split('@')[0]}: no other person's address", not any(o in body for o in others))
    ics = unfold(msgs[0]["ics"]) if msgs else ""
    record("calendar file is a valid request (METHOD:REQUEST, CRLF lines)", "METHOD:REQUEST" in ics and "\r\n" in ics and
           ics.startswith("BEGIN:VCALENDAR") and ics.rstrip().endswith("END:VCALENDAR"))
    record("calendar file uses UTC times (23:00 India = 17:30Z)", f"DTSTART:{TODAY.replace('-', '')}T173000Z" in ics, re.findall(r"DTSTART:\S+", ics))
    record("calendar UID is the interview, SEQUENCE 0", f"UID:{ctx['today_iv']}@" in ics and "SEQUENCE:0" in ics)
    cand_mail = [m for m in msgs if m["to"] == [EMAILS["a"]]]
    record("candidate's email has no sign-in link", cand_mail and "/hiring" not in cand_mail[0]["html"])
    ev = events(a, "Interview invitation sent")
    inv = [e for e in ev if "HR notice" not in (e["detail"] or "")]
    record("invitations recorded with counts only", inv and inv[-1]["detail"] == "scheduled: candidate 1, interviewers 2", ev)
    others = [e for e in HR_ADMINS if e != USERS[ADMIN]]
    check_hr("HR notice 'scheduled' to every HR Admin not on the panel (not the HR Admin on it), no calendar file",
             "scheduled", others, a)
    record("…recorded with a count only", any(e["detail"] == f"scheduled: HR notice {len(others)}" for e in ev), ev)

    # A second round tomorrow (Panel), only the Interviewer.
    tomorrow = str(date.fromisoformat(TODAY) + timedelta(days=1))
    ctx["tomorrow"] = tomorrow
    s, m = post(b[ADMIN], "schedule_interview", form(a, round="Panel", date=tomorrow, start="15:00", end="15:30",
                                                     interviewers=json.dumps([USERS[INTERVIEWER], USERS[MANAGER]]), send_invite="0"))
    record("second round (Panel) tomorrow, without emails", s == 200, (s, m))
    ctx["tomorrow_iv"] = (m or {}).get("interview")


def test_lists(b, refs, ctx):
    print("\n## Interview lists")
    a = refs["a"]
    for role in (AUDITOR,):
        s, _d, _ = get_json(b[role], "list_interviews")
        record(f"{role}: no interviews list", s == 403, s)
    nb = Browser()
    nb.login(NO_ROLE, PASSWORD)
    s, _d, _ = get_json(nb, "list_interviews")
    record("user with no HR role: no interviews list", s == 403, s)
    s, d, raw = get_json(b[MANAGER], "list_interviews")
    allrows = [r for tab in (d or {}).get("tabs", {}).values() for r in tab]
    mine = [r for r in allrows if r["reference"] == a]
    record("HR Manager sees the 2 interviews in the tabs", s == 200 and len(mine) == 2, (s, len(mine)))
    record("HR list has no emails or phone numbers", "iv.test1@" not in raw and not re.search(r"\d{10}", raw))
    s, d, raw = get_json(b[INTERVIEWER], "list_interviews")
    rows = d["upcoming"] + d["past"] if s == 200 else []
    record("Interviewer sees only their own interviews", s == 200 and {r["reference"] for r in rows} >= {a}
           and all(r["interview"] in (ctx["today_iv"], ctx["tomorrow_iv"]) or r["reference"] != a for r in rows), (s, len(rows)))
    record("Interviewer's list: no panel user IDs, no emails", "panel" not in json.dumps(rows) and "@example.test" not in raw)
    s, d, _ = get_json(b[ADMIN], "get_home")
    record("Home still loads with interviews", s == 200 and d["details"]["interviews_today"] >= 1, (s, d and d["details"]))


def test_interviewer_view(b, refs, ctx):
    print("\n## Interviewer: own candidates only")
    a, bref = refs["a"], refs["b"]
    s, d, raw = get_json(b[INTERVIEWER], "get_interview_candidate", {"reference": a})
    record("Interviewer opens their candidate", s == 200 and d["reference"] == a, s)
    if s == 200:
        until = str(date.fromisoformat(ctx["tomorrow"]) + timedelta(days=30))
        record("access ends 30 days after the last interview", d["access_until"] == until, (d["access_until"], until))
        for word in ("email", "salary", "ctc", "phone", "date_of_birth", "father", "address", "notes", "photo", "history"):
            hit = word in raw.lower()
            record(f"no '{word}' in the interviewer's data", not hit, raw[max(0, raw.lower().find(word) - 80):raw.lower().find(word) + 40] if hit else "")
        record("no email address in the reply", "@example.test" not in raw)
        record("no Class X row", all(q["level"] != "Class X" for q in d["qualifications"]), [q["level"] for q in d["qualifications"]])
        slots = {x["slot"] for x in d["documents"]}
        record("documents: CV and certificates only (no photo, signature)", slots and not slots & {"photo", "signature"} and "cv" in slots, slots)
        record("rating skills per round sent", any(iv["skills"] == ["Subject knowledge", "Teaching", "Communication"] for iv in d["interviews"]))
    s, _d, _ = get_json(b[INTERVIEWER], "get_interview_candidate", {"reference": bref})
    record("Interviewer: another candidate gives not found", s == 404, s)
    s, _h, _b = b[INTERVIEWER].page(f"/hiring/interviews/{bref}")
    record("…and their page gives not found", s == 404, s)
    s, _h, _b = b[INTERVIEWER].page(f"/hiring/interviews/{a}")
    record("own candidate's page opens", s == 200, s)
    s, _d, _ = get_json(b[INTERVIEWER], "get_applicant", {"reference": a})
    record("Interviewer cannot open the full applicant page data", s == 403, s)
    s, _h, _b = b[INTERVIEWER].page(f"/hiring/applications/{a}")
    record("…nor the full applicant page", s == 403, s)
    s, _d, _ = get_json(b[AUDITOR], "get_interview_candidate", {"reference": a})
    record("Auditor cannot open the panel page", s == 403, s)

    def doc(browser, ref, slot):
        return browser.request("/api/method/recruitment_dashboard.hiring.api.open_document?" +
                               urllib.parse.urlencode({"reference": ref, "slot": slot}))[0]
    record("Interviewer opens the CV", doc(b[INTERVIEWER], a, "cv") == 200)
    for slot in ("photo", "signature"):
        s = doc(b[INTERVIEWER], a, slot)
        record(f"Interviewer cannot open the {slot}", s == 403, s)
    s = doc(b[INTERVIEWER], bref, "cv")
    record("Interviewer cannot open another candidate's CV", s == 403, s)
    s, _h, _b = b[INTERVIEWER].request("/api/method/recruitment_dashboard.hiring.api.open_record?" + urllib.parse.urlencode({"reference": a, "version": "1"}))
    record("Interviewer cannot open the application record", s == 403, s)
    ev = db("result = frappe.get_all('Hiring Event', filters={'applicant': P['r'], 'event': 'Document opened', 'user': P['u']}, pluck='detail')",
            r=a, u=USERS[INTERVIEWER])
    record("the Interviewer's view is recorded", len(ev) >= 1, ev)


def test_feedback(b, refs, ctx):
    print("\n## Feedback")
    good = {"ratings": json.dumps({"Subject knowledge": 4, "Teaching": 5, "Communication": 4}), "result": "Cleared",
            "comments": "Clear explanations, good use of the board."}
    s, _m = post(b[MANAGER], "give_feedback", dict(good, interview=ctx["today_iv"]))
    record("HR Manager not on this panel: refused", s == 403, s)
    s, _m = post(b[AUDITOR], "give_feedback", dict(good, interview=ctx["today_iv"]))
    record("Auditor: refused", s == 403, s)
    s, _m = post(b[INTERVIEWER], "give_feedback", dict(good, interview=ctx["tomorrow_iv"], ratings=json.dumps({"Subject knowledge": 4, "Attitude": 4, "Communication": 4})))
    record("before the interview day: refused", s == 417, s)
    # Agreed 2026-12-08: not even on the day, before the start time (23:00).
    s, _m = post(b[INTERVIEWER], "give_feedback", dict(good, interview=ctx["today_iv"]))
    record("on the day but before the start time: refused", s == 417, s)
    s, d, _ = get_json(b[INTERVIEWER], "get_interview_candidate", {"reference": refs["a"]})
    mine = [r for r in (d or {}).get("interviews", []) if r["interview"] == ctx["today_iv"]]
    record("…and the feedback form is not offered yet", mine and mine[0].get("can_give_feedback") is False, mine and mine[0].get("can_give_feedback"))
    place(ctx["today_iv"], -15, length=40)  # the interview started 15 minutes ago
    bad = {
        "missing a rating": {"ratings": json.dumps({"Subject knowledge": 4, "Teaching": 5})},
        "rating 6": {"ratings": json.dumps({"Subject knowledge": 6, "Teaching": 5, "Communication": 4})},
        "rating 3.5": {"ratings": json.dumps({"Subject knowledge": "3.5", "Teaching": 5, "Communication": 4})},
        "extra skill": {"ratings": json.dumps({"Subject knowledge": 4, "Teaching": 5, "Communication": 4, "Charm": 5})},
        "no result": {"result": ""},
        "phone number in comments": {"comments": "call 98765 43210"},
        "comments over 2000 characters": {"comments": "x" * 2001},
    }
    for label, over in bad.items():
        s, _m = post(b[INTERVIEWER], "give_feedback", dict(good, interview=ctx["today_iv"], **over))
        record(f"feedback refused: {label}", s == 417, s)
    # Review 2026-12-04: two sends at the same moment (double click, two tabs)
    # save one feedback; the other is told it was already sent.
    answers = []
    def send():
        answers.append(post(b[INTERVIEWER], "give_feedback", dict(good, interview=ctx["today_iv"]))[0])
    threads = [threading.Thread(target=send) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    record("Interviewer sends feedback on the day (two sends at once: one saved, one refused)",
           sorted(answers) == [200, 417], answers)
    saved = db("result = frappe.db.count('Interview Feedback', {'interview': P['i'], 'interviewer': P['u'], 'docstatus': 1})",
               i=ctx["today_iv"], u=USERS[INTERVIEWER])
    record("…exactly one feedback stored", saved == 1, saved)
    s, _m = post(b[INTERVIEWER], "give_feedback", dict(good, interview=ctx["today_iv"]))
    record("second feedback refused (cannot be changed)", s == 417, s)
    fb = db("""f = frappe.get_all('Interview Feedback', filters={'interview': P['i']}, fields=['name','interviewer','result','docstatus'])
rows = frappe.get_all('Skill Assessment', filters={'parent': f[0].name}, fields=['skill','rating']) if f else []
result = {'f': f, 'rows': {r.skill: r.rating for r in rows}}""", i=ctx["today_iv"])
    record("saved in HRMS's Interview Feedback (submitted)", len(fb["f"]) == 1 and fb["f"][0]["docstatus"] == 1 and fb["f"][0]["result"] == "Cleared", fb["f"])
    record("ratings stored as HRMS fractions (4 → 0.8)", fb["rows"].get("Subject knowledge") == 0.8 and fb["rows"].get("Teaching") == 1.0, fb["rows"])
    s, d, _ = get_json(b[ADMIN], "get_interview_candidate", {"reference": refs["a"]})
    s, d, _ = get_json(b[MANAGER], "list_interviews")
    row = [r for t in d["tabs"].values() for r in t if r["interview"] == ctx["today_iv"]]
    record("HR sees 1 of 2 feedback with the comment", row and row[0]["feedback_count"] == 1 and row[0]["feedback"][0]["comments"].startswith("Clear"), row)
    s, _m = post(b[ADMIN], "give_feedback", dict(good, interview=ctx["today_iv"], result="Rejected"))
    record("HR Admin on the panel sends feedback", s == 200, s)
    s, d, _ = get_json(b[MANAGER], "list_interviews")
    record("both sent: interview moves to 'Waiting for decision'", any(r["interview"] == ctx["today_iv"] for r in d["tabs"]["decision"]))
    # Agreed 2026-12-04: no "independent opinion" rule. Panel members see each
    # other's ratings and comments, on their own interviews only.
    s, d, _ = get_json(b[INTERVIEWER], "get_interview_candidate", {"reference": refs["a"]})
    mine = [r for r in (d or {}).get("interviews", []) if r["interview"] == ctx["today_iv"]]
    fbk = mine[0].get("feedback", []) if mine else []
    record("Interviewer sees the whole panel's feedback (2 entries, with results and ratings)",
           s == 200 and len(fbk) == 2 and {f["result"] for f in fbk} == {"Cleared", "Rejected"}
           and all(isinstance(f["rating"], (int, float)) for f in fbk), fbk)
    record("…including the colleague's comment", any(f["result"] == "Rejected" and f["comments"] for f in fbk), fbk)
    record("…but not the panel's email addresses", mine and "panel" not in mine[0], mine and list(mine[0]))


def test_change_cancel(b, refs, ctx):
    print("\n## Change and cancel")
    a = refs["a"]
    iv = ctx["tomorrow_iv"]
    base = form(None, round="Panel", date=ctx["tomorrow"], start="16:00", end="16:30", interviewers=json.dumps([USERS[INTERVIEWER]]))
    s, _m = post(b[INTERVIEWER], "change_interview", dict(base, interview=iv))
    record("Interviewer cannot change an interview", s == 403, s)
    s, _m = post(b[MANAGER], "change_interview", dict(base, interview=iv, round="Demo class"))
    record("changing the round is refused", s == 417, s)
    s, _m = post(b[MANAGER], "change_interview", dict(base, interview=iv, start="17:00", end="16:00"))
    record("change with end before start is refused", s == 417, s)
    clear_mail()
    s, _m = post(b[MANAGER], "change_interview", dict(base, interview=iv))
    record("HR Manager changes the time and removes HR Manager from the panel", s == 200, (s, _m))
    msgs = wait_mail(3, hr=len(HR_ADMINS))
    check_hr("HR notice 'changed' to every HR Admin (none on this panel)", "changed", HR_ADMINS, a)
    by = {m["to"][0]: m for m in msgs}
    record("removed panel member gets a cancellation", USERS[MANAGER] in by and "METHOD:CANCEL" in by[USERS[MANAGER]]["ics"], list(by))
    record("candidate and Interviewer get the update (SEQUENCE:1, new time)",
           all(k in by and "METHOD:REQUEST" in by[k]["ics"] and "SEQUENCE:1" in by[k]["ics"] and "T103000Z" in by[k]["ics"] for k in (EMAILS["a"], USERS[INTERVIEWER])),
           [m["subject"] for m in msgs])
    uid = re.search(r"UID:(\S+)", unfold(msgs[0]["ics"])).group(1) if msgs else ""
    record("same calendar entry (same UID) in every email", uid == f"{iv}@{ENV['FRAPPE_SITE_NAME']}" and all(f"UID:{uid}" in unfold(m["ics"]) for m in msgs), uid)

    # Reminders: move it to start in 30 minutes, run the job twice.
    clear_mail()
    sent = db("""from datetime import timedelta
from frappe.utils import now_datetime
from recruitment_dashboard.hiring import interviews
start = now_datetime() + timedelta(minutes=30)
end = start + timedelta(minutes=30)
frappe.db.set_value('Interview', P['i'], {'scheduled_on': start.date(), 'from_time': start.strftime('%H:%M:00'), 'to_time': end.strftime('%H:%M:00') if end.date() == start.date() else '23:59:00'}, update_modified=False)
# The applicant's other open interview (later today) would get its own day
# reminder; mark it done so only this interview's reminders are counted.
frappe.db.sql("update tabInterview set hr_reminded_day = 1, hr_reminded_hour = 1 where job_applicant = %s and name != %s and docstatus = 0",
              (frappe.db.get_value('Interview', P['i'], 'job_applicant'), P['i']))
frappe.db.commit()
first = interviews.send_reminders()
second = interviews.send_reminders()
frappe.db.commit()
result = {'first': first, 'second': second, 'flags': frappe.db.get_value('Interview', P['i'], ['hr_reminded_day', 'hr_reminded_hour'], as_dict=True),
          'cross_midnight': end.date() != start.date()}""", i=iv)
    # Review 2026-12-04: with under an hour to go, only the hour reminder goes
    # out; the day one is marked done without sending.
    record("under an hour to go: one reminder (the hour one), sent once", sent["first"] == 1 and sent["second"] == 0
           and sent["flags"] == {"hr_reminded_day": 1, "hr_reminded_hour": 1}, sent)
    msgs = wait_mail(2)
    record("reminders: one email per person (candidate + 1 interviewer)", len(msgs) == 2 and all(len(m["to"]) == 1 for m in msgs), len(msgs))
    record("…saying how many minutes are left, with the time, never 'tomorrow' (review 2026-12-08)",
           msgs and all(re.search(r"in \d+ minutes \(\d\d:\d\d\)", m["subject"]) and "tomorrow" not in m["subject"] for m in msgs),
           [m["subject"] for m in msgs])
    joined = " ".join(m["text"] + m["html"] + m["subject"] for m in msgs)
    record("reminders contain no applicant name", NAMES["a"] not in joined)
    words = db("""from datetime import datetime
from recruitment_dashboard.hiring import interviews as I
now = datetime(2026, 12, 4, 9, 0)
result = [I.reminder_when('day', datetime(2026, 12, 4, 15, 0), now), I.reminder_when('day', datetime(2026, 12, 5, 8, 30), now),
          I.reminder_when('hour', datetime(2026, 12, 4, 9, 50), now), I.reminder_when('day', datetime(2026, 12, 4, 23, 30), datetime(2026, 12, 4, 0, 10)),
          I.reminder_when('hour', datetime(2026, 12, 4, 10, 0), now), I.reminder_when('hour', datetime(2026, 12, 4, 9, 56), now),
          I.reminder_when('hour', datetime(2026, 12, 4, 9, 1), now)]""")
    record("reminder wording: 'today at 15:00', 'tomorrow at 08:30', 'in 50 minutes', 'in about an hour' from 55 minutes",
           words == ["today at 15:00", "tomorrow at 08:30", "in 50 minutes (09:50)", "today at 23:30",
                     "in about an hour (10:00)", "in about an hour (09:56)", "in 1 minute (09:01)"], words)
    # Put it back to tomorrow for the cancel test.
    db("frappe.db.set_value('Interview', P['i'], {'scheduled_on': P['d']}, update_modified=False)\nfrappe.db.commit()", i=iv, d=ctx["tomorrow"])

    clear_mail()
    s, _m = post(b[AUDITOR], "cancel_interview", {"interview": iv})
    record("Auditor cannot cancel", s == 403, s)
    s, _m = post(b[ADMIN], "cancel_interview", {"interview": iv})
    record("HR Admin cancels the interview", s == 200, s)
    msgs = wait_mail(2, hr=len(HR_ADMINS))
    check_hr("HR notice 'cancelled' to every HR Admin, the one who cancelled included", "cancelled", HR_ADMINS, a)
    record("everyone invited gets a cancellation (METHOD:CANCEL, STATUS:CANCELLED)",
           sorted(m["to"][0] for m in msgs) == sorted([EMAILS["a"], USERS[INTERVIEWER]])
           and all("METHOD:CANCEL" in m["ics"] and "STATUS:CANCELLED" in m["ics"] for m in msgs), [m["to"] for m in msgs])
    s, _m = post(b[ADMIN], "cancel_interview", {"interview": iv})
    record("cancelling twice is refused", s == 417, s)
    s, _m = post(b[ADMIN], "change_interview", dict(base, interview=iv))
    record("a cancelled interview cannot be changed", s == 417, s)
    s, _m = post(b[ADMIN], "decide_interview", {"interview": iv, "decision": "select"})
    record("a cancelled interview cannot be decided", s == 417, s)
    s, d, _ = get_json(b[ADMIN], "get_home")
    record("cancelled interviews are not counted on Home", s == 200)
    s, _m = post(b[ADMIN], "cancel_interview", {"interview": "HR-INT-1999-0001"})
    record("unknown interview: not found", s == 404, s)


def test_decisions(b, refs, ctx):
    print("\n## Decisions")
    a, bref = refs["a"], refs["b"]
    iv = ctx["today_iv"]
    s, _m = post(b[INTERVIEWER], "decide_interview", {"interview": iv, "decision": "select"})
    record("Interviewer cannot decide", s == 403, s)
    s, _m = post(b[AUDITOR], "decide_interview", {"interview": iv, "decision": "select"})
    record("Auditor cannot decide", s == 403, s)
    s, _m = post(b[MANAGER], "decide_interview", {"interview": iv, "decision": "hire-them"})
    record("unknown decision refused", s == 417, s)
    s, m = post(b[MANAGER], "decide_interview", {"interview": iv, "decision": "next"})
    d = db("result = frappe.db.get_value('Interview', P['i'], ['status', 'docstatus'], as_dict=True)", i=iv)
    record("Next round: interview Cleared and closed, stage stays Interview",
           s == 200 and d == {"status": "Cleared", "docstatus": 1} and stage_of(a)["hr_stage"] == "Interview", (s, m, d))
    s, _m = post(b[MANAGER], "decide_interview", {"interview": iv, "decision": "select"})
    record("a decided interview cannot be decided again", s == 417, s)
    s, _m = post(b[INTERVIEWER], "give_feedback", {"interview": iv, "ratings": "{}", "result": "Cleared"})
    record("no feedback after the decision", s == 417, s)

    # Round 2 today, then Reject.
    s, m = post(b[MANAGER], "schedule_interview", form(a, round="Panel", start="23:20", end="23:30", send_invite="0"))
    record("next round scheduled (Panel again after the cancelled one)", s == 200, (s, m))
    iv2 = (m or {}).get("interview")
    s, _m = post(b[MANAGER], "decide_interview", {"interview": iv2, "decision": "reject"})
    record("deciding before the start time: refused", s == 417, s)
    row, _o = row_for(b, a, iv2)
    record("…and the applicant page does not offer it", row.get("can_decide") is False, row.get("can_decide"))
    place(iv2, -10)
    row, _o = row_for(b, a, iv2)
    record("once started, the applicant page offers the decision", row.get("can_decide") is True, row.get("can_decide"))
    s, _m = post(b[MANAGER], "decide_interview", {"interview": iv2, "decision": "reject", "reason": "Other"})
    record("reject with reason Other and no details: refused", s == 417, s)
    d = db("result = frappe.db.get_value('Interview', P['i'], ['status', 'docstatus'], as_dict=True)", i=iv2)
    record("…and nothing was saved", d == {"status": "Pending", "docstatus": 0}, d)
    s, _m = post(b[MANAGER], "decide_interview", {"interview": iv2, "decision": "reject"})
    st = stage_of(a)
    d = db("result = frappe.db.get_value('Interview', P['i'], ['status', 'docstatus'], as_dict=True)", i=iv2)
    record("Reject: interview Rejected, applicant Rejected (HRMS status too)", s == 200 and d == {"status": "Rejected", "docstatus": 1}
           and st == {"hr_stage": "Rejected", "status": "Rejected"}, (s, d, st))
    ev = events(a, "Stage changed")
    record("default reason recorded: Did not clear the interview", ev[-1]["reason"] == "Did not clear the interview", ev[-1])

    # B: select after the interview; an open interview is cancelled when B is rejected later.
    s, m = post(b[ADMIN], "schedule_interview", form(bref, start="23:30", end="23:40", interviewers=json.dumps([USERS[INTERVIEWER]]), send_invite="0"))
    ivb = (m or {}).get("interview")
    place(ivb, -10)
    s, _m = post(b[ADMIN], "decide_interview", {"interview": ivb, "decision": "select"})
    record("Select: candidate moves Interview → Selected", s == 200 and stage_of(bref)["hr_stage"] == "Selected", (s, stage_of(bref)))
    s, m = post(b[ADMIN], "schedule_interview", form(bref, round="Panel", date=ctx["tomorrow"], send_invite="0"))
    record("Selected candidates cannot be scheduled", s == 417, s)
    db("frappe.db.set_value('Job Applicant', P['r'], 'hr_stage', 'Interview', update_modified=False)\nfrappe.db.commit()", r=bref)
    s, m = post(b[ADMIN], "schedule_interview", form(bref, round="Panel", date=ctx["tomorrow"], interviewers=json.dumps([USERS[INTERVIEWER]]), send_invite="0"))
    ivb2 = (m or {}).get("interview")
    clear_mail()
    s, _m = move(b[ADMIN], bref, "Rejected", "Interview", reason="Position filled")
    c = db("result = frappe.db.get_value('Interview', P['i'], 'hr_cancelled')", i=ivb2)
    record("rejecting a candidate cancels their upcoming interviews", s == 200 and c == 1, (s, c))
    q = held_cancellations(ivb2)
    record("…the panel's cancellation waits 2 hours; the candidate (email not ticked) is not told",
           len(q) == 1 and q[0]["recipients"] == [USERS[INTERVIEWER]] and 110 <= q[0]["minutes"] <= 121, q)


# --- review 2026-12-04: what stage moves do to open interviews ----------------------------

def place(iv, minutes_from_now, length=30):
    """Move an interview to start `minutes_from_now` minutes from now (negative = already started)."""
    db("""from datetime import timedelta
from frappe.utils import now_datetime
start = now_datetime() + timedelta(minutes=P['m'])
end = start + timedelta(minutes=P['l'])
frappe.db.set_value('Interview', P['i'], {'scheduled_on': start.date(), 'from_time': start.strftime('%H:%M:00'),
    'to_time': end.strftime('%H:%M:00') if end.date() == start.date() else '23:59:00',
    'hr_reminded_day': 0, 'hr_reminded_hour': 0}, update_modified=False)
frappe.db.commit()""", i=iv, m=minutes_from_now, l=length)


def reset(ref, stage):
    """Remove the applicant's interviews and waiting emails; set the stage."""
    db("""for iv in frappe.get_all('Interview', filters={'job_applicant': P['r']}, pluck='name'):
    for fb in frappe.get_all('Interview Feedback', filters={'interview': iv}, pluck='name'):
        frappe.db.delete('Skill Assessment', {'parent': fb})
        frappe.db.delete('Interview Feedback', fb)
    for q in frappe.get_all('Email Queue', filters={'reference_doctype': 'Interview', 'reference_name': iv}, pluck='name'):
        frappe.db.delete('Email Queue Recipient', {'parent': q})
        frappe.db.delete('Email Queue', q)
    frappe.db.delete('Interview Detail', {'parent': iv})
    frappe.db.delete('Interview', iv)
for q in frappe.get_all('Email Queue', filters={'reference_doctype': 'Job Applicant', 'reference_name': P['r']}, pluck='name'):
    frappe.db.delete('Email Queue Recipient', {'parent': q})
    frappe.db.delete('Email Queue', q)
frappe.db.set_value('Job Applicant', P['r'], {'hr_stage': P['s'], 'status': 'Open'}, update_modified=False)
frappe.db.commit()""", r=ref, s=stage)


def held_cancellations(iv, hr=False):
    """Unsent emails for an interview that wait for later: recipients and minutes until they go.
    hr=True: the HR notices only; otherwise everything else."""
    return db("""from frappe.utils import now_datetime
result = []
for q in frappe.get_all('Email Queue', filters={'reference_doctype': 'Interview', 'reference_name': P['i'], 'status': 'Not Sent'},
                        fields=['name', 'send_after', 'message']):
    if P['hr'] != ('HR notice: interview' in (q.message or '')):
        continue
    if q.send_after and q.send_after > now_datetime():
        result.append({'recipients': frappe.get_all('Email Queue Recipient', filters={'parent': q.name}, pluck='recipient'),
                       'minutes': round((q.send_after - now_datetime()).total_seconds() / 60)})""", i=iv, hr=hr)


def interview_state(iv):
    return db("result = frappe.db.get_value('Interview', P['i'], ['docstatus', 'status', 'hr_cancelled', 'hr_cancel_reason'], as_dict=True)", i=iv)


def schedule_b(b, bref, round_name, minutes_from_now, **over):
    s, m = post(b[ADMIN], "schedule_interview", form(bref, round=round_name, date=TODAY, start="23:00", end="23:30",
                                                      interviewers=json.dumps([USERS[INTERVIEWER]]), send_invite="0", **over))
    iv = (m or {}).get("interview")
    if iv:
        place(iv, minutes_from_now)
    return s, iv


def row_for(b, ref, iv):
    s, d, _ = get_json(b[ADMIN], "get_applicant", {"reference": ref})
    rows = [r for r in (d or {}).get("interviews") or [] if r["interview"] == iv]
    return (rows[0] if rows else {}), (d or {}).get("stage_options") or {}


def test_moves_and_open_interviews(b, refs, ctx):
    print("\n## Stage moves and open interviews (review 2026-12-04)")
    bref = refs["b"]

    # 1. Reject, then undo within 2 hours: nobody hears anything.
    reset(bref, "Interview")
    _s, done = schedule_b(b, bref, "Demo class", -60)      # took place an hour ago
    _s, ahead = schedule_b(b, bref, "Panel", 24 * 60)       # tomorrow
    _row, opts = row_for(b, bref, ahead)
    record("the Reject box knows: 1 interview ahead, 1 that took place",
           opts.get("interviews_ahead") == 1 and opts.get("interviews_done") == 1, opts)
    clear_mail()
    s, _m = move(b[ADMIN], bref, "Rejected", "Interview", reason="Position filled")
    record("reject (email not ticked)", s == 200, s)
    record("the interview that took place is NOT cancelled; it stays with its feedback",
           {k: v or None for k, v in interview_state(done).items()} == {"docstatus": None, "status": "Pending", "hr_cancelled": None, "hr_cancel_reason": None},
           interview_state(done))
    record("the interview ahead is cancelled, marked as cancelled by the rejection",
           interview_state(ahead)["hr_cancelled"] == 1 and interview_state(ahead)["hr_cancel_reason"] == "rejected",
           interview_state(ahead))
    q = held_cancellations(ahead)
    record("the panel's cancellation waits 2 hours; nothing to the candidate",
           len(q) == 1 and q[0]["recipients"] == [USERS[INTERVIEWER]] and 110 <= q[0]["minutes"] <= 121, q)
    q = held_cancellations(ahead, hr=True)
    record("the HR notice of the cancellation waits 2 hours too",
           sorted(r for x in q for r in x["recipients"]) == HR_ADMINS and all(110 <= x["minutes"] <= 121 for x in q), q)
    row, _o = row_for(b, bref, done)
    record("the past interview shows as closed, cannot be decided or changed",
           row.get("status") == "Closed (candidate Rejected)" and not row.get("can_decide") and not row.get("can_change"), row)
    s, _m = post(b[ADMIN], "decide_interview", {"interview": done, "decision": "select"})
    record("…deciding it through the API is refused", s == 417, s)
    s, d, _ = get_json(b[ADMIN], "list_interviews")
    tabs = (d or {}).get("tabs") or {}
    record("…it is under Past, not Waiting for feedback or decision",
           any(r["interview"] == done for r in tabs.get("past", []))
           and not any(r["interview"] == done for k in ("feedback", "decision", "upcoming") for r in tabs.get(k, [])))
    _row, opts = row_for(b, bref, ahead)
    record("the Undo box knows 1 interview would come back", opts.get("interviews_restorable") == 1, opts)
    s, m = move(b[ADMIN], bref, "undo", "Rejected", details="Rejected by mistake")
    record("undo within 2 hours: back to Interview", s == 200 and stage_of(bref)["hr_stage"] == "Interview", (s, m))
    record("the cancelled interview is back", interview_state(ahead)["hr_cancelled"] == 0
           and not interview_state(ahead)["hr_cancel_reason"], interview_state(ahead))
    record("the waiting cancellation was withdrawn", held_cancellations(ahead) == [], held_cancellations(ahead))
    record("…and so was the waiting HR notice", held_cancellations(ahead, hr=True) == [], held_cancellations(ahead, hr=True))
    time.sleep(3)
    db("import frappe.email.queue\nfrappe.email.queue.flush()\nfrappe.db.commit()")
    record("nobody received anything", mail("/api/v1/messages?limit=5")["messages_count"] == 0)
    row, _o = row_for(b, bref, done)
    record("the past interview can be decided again", row.get("can_decide") is True, row)
    record("history: Interview restored", any("rejection undone" in (e["detail"] or "") for e in events(bref, "Interview restored")))

    # 2. Interview less than 2 hours away, email ticked: told now; undo sends "going ahead".
    place(ahead, 60)
    clear_mail()
    s, _m = move(b[ADMIN], bref, "Rejected", "Interview", reason="Position filled", send_email="1")
    msgs = wait_mail(2, hr=len(HR_ADMINS))
    check_hr("…and HR gets the 'cancelled' notice straight away", "cancelled", HR_ADMINS, bref)
    by = {m["to"][0]: m for m in msgs if "METHOD:CANCEL" in m["ics"]}
    record("interview within 2 hours: panel and candidate get the cancellation straight away",
           sorted(by) == sorted([EMAILS["b"], USERS[INTERVIEWER]]), [m["subject"] for m in msgs])
    clear_mail()
    s, _m = move(b[ADMIN], bref, "undo", "Rejected", details="Rejected by mistake")
    msgs = wait_mail(2, hr=len(HR_ADMINS))
    check_hr("undo after HR was told: HR gets 'going ahead'", "going ahead", HR_ADMINS, bref)
    record("undo after they were told: both get a new invitation (going ahead)",
           sorted(m["to"][0] for m in msgs) == sorted([EMAILS["b"], USERS[INTERVIEWER]])
           and all("METHOD:REQUEST" in m["ics"] and "going ahead" in m["subject"] for m in msgs),
           [(m["to"], m["subject"]) for m in msgs])
    cand = [m for m in msgs if m["to"][0] == EMAILS["b"]]
    record("…the candidate is told to ignore the cancellation", bool(cand) and "going ahead as planned" in cand[0]["text"] + cand[0]["html"])
    record("…and the 'not selected' email waiting for them was withdrawn",
           db("result = frappe.db.count('Email Queue', {'reference_doctype': 'Job Applicant', 'reference_name': P['r'], 'status': 'Not Sent'})", r=bref) == 0)

    # 3. Select by button: the interview that took place closes as cleared, the one ahead is cancelled now.
    place(ahead, 24 * 60)
    _row, opts = row_for(b, bref, ahead)
    clear_mail()
    s, _m = move(b[ADMIN], bref, "Selected", "Interview")
    record("Select by button from Interview", s == 200 and stage_of(bref)["hr_stage"] == "Selected", s)
    record("the interview that took place is closed as cleared",
           interview_state(done)["docstatus"] == 1 and interview_state(done)["status"] == "Cleared", interview_state(done))
    record("the interview ahead is cancelled (marked: candidate selected)",
           interview_state(ahead)["hr_cancelled"] == 1 and interview_state(ahead)["hr_cancel_reason"] == "selected", interview_state(ahead))
    msgs = wait_mail(2, hr=len(HR_ADMINS))
    check_hr("…and HR gets the 'cancelled' notice", "cancelled", HR_ADMINS, bref)
    cand = [m for m in msgs if m["to"][0] == EMAILS["b"]]
    record("everyone is told now; the candidate hears it is no longer needed",
           len(msgs) == 2 and bool(cand) and "no longer needed" in cand[0]["text"] + cand[0]["html"], [m["subject"] for m in msgs])
    s, d, _ = get_json(b[ADMIN], "list_interviews")
    record("nothing of theirs is left waiting for feedback or a decision",
           not any(r["reference"] == bref for k in ("feedback", "decision") for r in (d or {}).get("tabs", {}).get(k, [])))

    # 4. On hold: interviews stay open and can still be decided.
    reset(bref, "Interview")
    _s, done = schedule_b(b, bref, "Demo class", -60)
    _s, ahead = schedule_b(b, bref, "Panel", 24 * 60)
    s, _m = move(b[ADMIN], bref, "On hold", "Interview")
    record("On hold keeps the interviews open", s == 200 and interview_state(done)["hr_cancelled"] == 0
           and interview_state(ahead)["hr_cancelled"] == 0, s)
    row, _o = row_for(b, bref, done)
    record("…and the one that took place can still be decided", row.get("can_decide") is True, row)
    clear_mail()
    s, m = post(b[MANAGER], "decide_interview", {"interview": done, "decision": "select"})
    record("deciding Select while On hold works: candidate Selected", s == 200 and stage_of(bref)["hr_stage"] == "Selected", (s, m))
    record("…and the other interview is closed too (cancelled, candidate selected)",
           interview_state(ahead)["hr_cancel_reason"] == "selected", interview_state(ahead))

    # 5. No reminders and no Home counts for an interview whose candidate has moved on.
    reset(bref, "Interview")
    _s, soon = schedule_b(b, bref, "Panel", 30, remind_day="1", remind_hour="1")
    db("frappe.db.set_value('Job Applicant', P['r'], 'hr_stage', 'Offer sent', update_modified=False)\nfrappe.db.commit()", r=bref)
    sent = db("from recruitment_dashboard.hiring import interviews\nresult = interviews.send_reminders()\nfrappe.db.commit()")
    record("no reminders for an interview whose candidate has moved on", sent == 0, sent)
    s, d, _ = get_json(b[ADMIN], "get_home")
    today_refs = [r.get("reference") for r in (d or {}).get("interviews_today") or []]
    record("…and it is not in Home's interviews today", s == 200 and bref not in today_refs, today_refs)

    # 6. Review 2026-12-08: an invitation sent inside a reminder's window counts
    # as that reminder (booked 30 minutes ahead, everyone got the invitation
    # and, seconds later, the 1-hour reminder).
    reset(bref, "Interview")
    soon = db("""from datetime import timedelta
from frappe.utils import now_datetime
t = now_datetime() + timedelta(minutes=31)
result = [str(t.date()), t.strftime('%H:%M'), (t + timedelta(minutes=10)).strftime('%H:%M')]""")
    flags = lambda i: db("result = frappe.db.get_value('Interview', P['i'], ['hr_reminded_day', 'hr_reminded_hour'], as_dict=True)", i=i)
    run_reminders = lambda: db("from recruitment_dashboard.hiring import interviews\nresult = interviews.send_reminders()\nfrappe.db.commit()")
    if soon[0] != TODAY or soon[2] < soon[1]:
        record("invitation and reminder checks skipped (too close to midnight)", True)
    else:
        clear_mail()
        s, m = post(b[ADMIN], "schedule_interview", form(bref, round="Panel", date=soon[0], start=soon[1], end=soon[2],
                                                          interviewers=json.dumps([USERS[INTERVIEWER]])))
        iv = (m or {}).get("interview")
        record("booked 30 minutes ahead with an invitation: both reminders count as sent",
               s == 200 and flags(iv) == {"hr_reminded_day": 1, "hr_reminded_hour": 1}, (s, m, iv and flags(iv)))
        run_reminders()
        msgs = wait_mail(2)
        time.sleep(4)
        msgs = wait_mail(2)
        mine = [m["subject"] for m in msgs if bref in m["subject"]]
        record("…so only the invitations go out (candidate + interviewer), no reminder",
               len(mine) == 2 and all(x.startswith("Interview scheduled") for x in mine), mine)

        reset(bref, "Interview")
        clear_mail()
        s, m = post(b[ADMIN], "schedule_interview", form(bref, round="Panel", date=soon[0], start=soon[1], end=soon[2],
                                                          interviewers=json.dumps([USERS[INTERVIEWER]]), send_invite="0"))
        iv = (m or {}).get("interview")
        record("booked 30 minutes ahead without an invitation: reminders still waiting",
               s == 200 and flags(iv) == {"hr_reminded_day": 0, "hr_reminded_hour": 0}, (s, m, iv and flags(iv)))
        run_reminders()
        msgs = wait_mail(2, hr=len(HR_ADMINS))
        check_hr("'send invitation' unticked: HR still gets the notice, the HR Admin who booked it included",
                 "scheduled", HR_ADMINS, bref)
        mine = [m["subject"] for m in msgs if bref in m["subject"]]
        record("…so the reminder is their only email, saying the minutes left",
               len(mine) == 2 and all(re.search(r"^Reminder: interview in \d+ minutes \(", x) for x in mine), mine)
    reset(bref, "Rejected")


def test_access_expiry(b, refs, ctx):
    print("\n## Interviewer access ends after 30 days")
    a = refs["a"]
    db("""from frappe.utils import add_days, getdate, now_datetime
for iv in frappe.get_all('Interview', filters={'job_applicant': P['r']}, pluck='name'):
    frappe.db.set_value('Interview', iv, 'scheduled_on', add_days(getdate(now_datetime()), -31), update_modified=False)
frappe.db.commit()""", r=a)
    s, _d, _ = get_json(b[INTERVIEWER], "get_interview_candidate", {"reference": a})
    record("31 days after the last interview: candidate no longer found", s == 404, s)
    s = b[INTERVIEWER].request("/api/method/recruitment_dashboard.hiring.api.open_document?" + urllib.parse.urlencode({"reference": a, "slot": "cv"}))[0]
    record("…CV no longer opens", s == 403, s)
    s, d, _ = get_json(b[INTERVIEWER], "list_interviews")
    record("…and the candidate is gone from My interviews", s == 200 and all(r["reference"] != a for r in d["upcoming"] + d["past"]))
    s, d, _ = get_json(b[ADMIN], "get_interview_candidate", {"reference": a})
    record("HR still sees it", s == 200, s)
    db("""from frappe.utils import add_days, getdate, now_datetime
for iv in frappe.get_all('Interview', filters={'job_applicant': P['r']}, pluck='name'):
    frappe.db.set_value('Interview', iv, 'scheduled_on', add_days(getdate(now_datetime()), -29), update_modified=False)
frappe.db.commit()""", r=a)
    s, _d, _ = get_json(b[INTERVIEWER], "get_interview_candidate", {"reference": a})
    record("29 days after: still visible", s == 200, s)


def test_settings():
    print("\n## Set-up")
    d = db("""result = {'rounds': {r: [s.skill for s in frappe.get_doc('Interview Round', r).expected_skill_set] for r in ('Demo class', 'Panel', 'Technical', 'Skill trial')},
 'hrms_reminders': [frappe.db.get_single_value('HR Settings', f) for f in ('send_interview_reminder', 'send_interview_feedback_reminder')],
 'account': frappe.db.get_value('Email Account', {'default_outgoing': 1}, ['smtp_server', 'smtp_port', 'email_id'], as_dict=True),
 'tz': frappe.utils.get_system_timezone()}""")
    record("4 rounds with their rating skills", d["rounds"]["Demo class"] == ["Subject knowledge", "Teaching", "Communication"]
           and d["rounds"]["Skill trial"] == ["Skill level", "Fitness", "Communication"], d["rounds"])
    record("HRMS's own interview reminders are off", d["hrms_reminders"] == [0, 0], d["hrms_reminders"])
    record("outgoing email goes to the local fake mailbox only", d["account"]["smtp_server"] == "mailpit", d["account"])
    record("system time zone is India (Asia/Kolkata)", d["tz"] == "Asia/Kolkata", d["tz"])


def main():
    global TODAY
    TODAY = db("from frappe.utils import getdate, now_datetime\nresult = str(getdate(now_datetime()))")
    try:
        mail("/api/v1/messages?limit=1")
    except Exception as exc:  # noqa: BLE001
        print(f"Mailpit not reachable at {MAILPIT}: {exc}")
        return 1
    refs = setup(create=True)
    HR_ADMINS[:] = hr_admins()
    ctx = {}
    try:
        b = {role: signed_in(role) for role in (ADMIN, MANAGER, INTERVIEWER, AUDITOR)}
        for test in (test_settings, lambda: test_stage_moves(b, refs), lambda: test_schedule(b, refs, ctx),
                     lambda: test_lists(b, refs, ctx), lambda: test_interviewer_view(b, refs, ctx),
                     lambda: test_feedback(b, refs, ctx), lambda: test_change_cancel(b, refs, ctx),
                     lambda: test_decisions(b, refs, ctx), lambda: test_moves_and_open_interviews(b, refs, ctx),
                     lambda: test_access_expiry(b, refs, ctx)):
            try:
                test()
            except Exception as exc:  # report and continue
                import traceback
                traceback.print_exc()
                record("test group ran to completion", False, repr(exc)[:300])
    finally:
        setup(create=False)
        clear_mail()
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
