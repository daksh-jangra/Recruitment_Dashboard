#!/usr/bin/env python3
"""Emails, duplicates and saved filters (phase 3, checkpoint 6) on the LOCAL stack.

Sends real signed applications to the ingest endpoint and signs in over HTTP
as the fake HR accounts, then checks, through the server and the local fake
mailbox (Mailpit), not the screen:
  - "Application received" goes to the applicant when the application arrives,
    from "Sequoia HR", with the reference, job, "please do not reply" and the
    HR contact address, and nothing else personal;
  - the same email address applying again for the same post is not stored:
    ingest replies "duplicate", the applicant is emailed their earlier
    reference once, and the first application's history notes it; a
    different post, or a rejection 6+ months old, is allowed;
  - stage emails (Shortlisted, Offer sent, Not selected) only when HR ticks
    the box; "Not selected" waits 2 hours and is withdrawn by an undo;
  - saved filters are personal, checked, limited to 20 and refused to roles
    without the Applications screen;
  - the "talent pool" filter and "Also applied for" on the applicant page.

Fake data only: every application uses a new random @example.test address and
everything created is removed afterwards.

Needs: the stack running and local-frappe/setup-site.sh completed.
Usage (from the project root):  python3 local-frappe/tests/test_hiring_emails.py
Exit code 0 = every test passed.
"""

import json
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_hiring_access import ENV, record, results, site  # noqa: E402
from test_hiring_applications import get_json as _get_json, signed_in  # noqa: E402
from test_hiring_interviews import ADMIN, AUDITOR, INTERVIEWER, MANAGER, USERS, clear_mail, mail, post  # noqa: E402
from test_ingest_e2e import build, fake_submission, send  # noqa: E402

RUN = secrets.token_hex(3)
JOB, OTHER_JOB = "tgt-math", "android-developer"
CONTACT = ENV.get("HIRING_CONTACT_EMAIL") or "hr@example.test"
FAKE_NAME = "Emltest Fakeperson " + "".join(chr(ord("a") + int(c, 16) % 26) for c in RUN)
FAKE_MOBILE = "+9198" + f"{int(RUN, 16) % 10**8:08d}"
FAKE_ADDRESS = f"12 Emltest Road {RUN}"
EMAIL_DOMAIN = "@example.test"
created_emails = []
_ip = [40]


def get_json(browser, method, **params):
    status, message, _body = _get_json(browser, method, params or None)
    return status, message


def new_email():
    email = f"eml.{RUN}.{secrets.token_hex(3)}{EMAIL_DOMAIN}"
    created_emails.append(email)
    return email


def apply(email, job=JOB):
    """Send one signed application, as the WordPress plugin does."""
    _ip[0] += 1
    rec, files = fake_submission(job_id=job, name=FAKE_NAME, email=email, mobile=FAKE_MOBILE,
                                 address_line1=FAKE_ADDRESS, ip=f"203.0.113.{_ip[0]}")
    status, body = send(build(rec, files))
    return rec, status, (body or {}).get("message") or {}


def applicant(ref):
    return site("result = frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, "
                "['name', 'hr_stage', 'email_id'], as_dict=True)", r=ref)


def events(ref, event=None):
    return site("""
name = frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name')
f = {'applicant': name}
if P['e']:
    f['event'] = P['e']
result = frappe.get_all('Hiring Event', filters=f, fields=['event', 'detail', 'reason', 'user'], order_by='creation')
""", r=ref, e=event)


def queue(ref):
    return site("""
name = frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name')
rows = frappe.get_all('Email Queue', filters={'reference_doctype': 'Job Applicant', 'reference_name': name},
                      fields=['name', 'status', 'send_after'], order_by='creation')
now = frappe.utils.now_datetime()
result = [{'status': r.status, 'held_minutes': round((r.send_after - now).total_seconds() / 60) if r.send_after else 0} for r in rows]
""", r=ref)


def flush():
    site("import frappe.email.queue\nfrappe.email.queue.flush()\nfrappe.db.commit()")


def inbox(address, count=1, timeout=60):
    """Messages Mailpit holds for one address (waits for at least `count`)."""
    end = time.time() + timeout
    found = []
    while True:
        data = mail(f"/api/v1/search?query=to:{address}&limit=50")
        found = data.get("messages") or []
        if len(found) >= count or time.time() > end:
            break
        flush()
        time.sleep(2)
    out = []
    for m in found:
        full = mail(f"/api/v1/message/{m['ID']}")
        out.append({"to": [t["Address"] for t in full["To"]], "cc": full.get("Cc") or [], "bcc": full.get("Bcc") or [],
                    "from_name": (full.get("From") or {}).get("Name"), "subject": full["Subject"],
                    "text": full.get("Text", ""), "html": full.get("HTML", ""),
                    "attachments": [a["FileName"] for a in full.get("Attachments") or []]})
    return sorted(out, key=lambda m: m["subject"])


def no_personal(message):
    body = message["subject"] + message["text"] + message["html"]
    return not any(v in body for v in (FAKE_NAME, FAKE_MOBILE, FAKE_ADDRESS, "1990"))


def reset_stage(ref, stage):
    site("""frappe.db.set_value('Job Applicant', frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name'),
'hr_stage', P['s'], update_modified=False)
frappe.db.commit()""", r=ref, s=stage)


def move(b, ref, target, expected, **extra):
    return post(b, "move_stage", dict({"reference": ref, "target": target, "expected": expected}, **extra))


REASON = "Not enough relevant experience"


# --- tests ---------------------------------------------------------------------------

def test_settings():
    print("\n## Sender and contact address")
    d = site("""import os
result = {'account': frappe.db.get_value('Email Account', {'default_outgoing': 1}, ['name', 'email_id', 'smtp_server'], as_dict=True),
          'contact': os.environ.get('HIRING_CONTACT_EMAIL')}""")
    record("emails are sent as \"Sequoia HR\" from the fake local address",
           d["account"]["name"] == "Sequoia HR" and d["account"]["email_id"].endswith("@example.test")
           and d["account"]["smtp_server"] == "mailpit", d["account"])
    record("the HR contact address comes from .env (fake locally)", d["contact"] == CONTACT and CONTACT.endswith(".test"),
           d["contact"])


def test_received(ctx):
    print("\n## \"Application received\" email")
    email = new_email()
    rec, status, msg = apply(email)
    record("a new application is accepted", status == 200 and msg.get("status") == "created", (status, msg.get("status")))
    ref = rec["reference"]
    ctx.update(email=email, ref=ref)
    msgs = inbox(email)
    record("one email reaches the applicant", len(msgs) == 1, len(msgs))
    if not msgs:
        return
    m = msgs[0]
    title = site("result = frappe.db.get_value('Job Opening', P['j'], 'job_title')", j=JOB)
    ctx["title"] = title
    record("subject gives the job title and reference", m["subject"] == f"Application received: {title} ({ref})", m["subject"])
    record("sender name is Sequoia HR", m["from_name"] == "Sequoia HR", m["from_name"])
    record("sent only to the applicant (no copies)", m["to"] == [email] and not m["cc"] and not m["bcc"], m["to"])
    record("says \"please do not reply\" and gives the HR contact address",
           "Please do not reply" in m["text"] and CONTACT in m["text"], CONTACT)
    record("no name, mobile, address or date of birth in the email", no_personal(m))
    record("no attachments", m["attachments"] == [], m["attachments"])
    ev = events(ref, "Email sent")
    record("history: \"Email sent: Application received\"", [e["detail"] for e in ev] == ["Application received"], ev)
    record("history has no email address", all("@" not in (e["detail"] or "") for e in ev))


def test_duplicates(ctx, b):
    print("\n## Applying again for the same post")
    email, ref = ctx["email"], ctx["ref"]
    clear_mail()
    rec, status, msg = apply(email.upper())  # same address, different letter case
    record("same email + same post: ingest replies \"duplicate\" with the form's own reference",
           status == 200 and msg == {"submission_uuid": rec["submission_uuid"], "reference": rec["reference"],
                                     "status": "duplicate"}, msg)
    record("the second application is not stored",
           site("result = frappe.db.count('Job Applicant', {'submission_uuid': P['u']})", u=rec["submission_uuid"]) == 0)
    record("still one application for that person and post",
           site("result = frappe.db.sql('select count(*) from `tabJob Applicant` where lower(email_id) = lower(%s) "
                "and job_title = %s', (P['e'], P['j']))[0][0]", e=email, j=JOB) == 1)
    msgs = inbox(email)
    record("the applicant is emailed once", len(msgs) == 1, len(msgs))
    if msgs:
        m = msgs[0]
        record("email gives the EARLIER reference, not the new one",
               ref in m["subject"] and ref in m["text"] and rec["reference"] not in m["text"] + m["subject"], m["subject"])
        record("email says the new one was not added", "has not been added" in m["text"])
        record("no personal details in that email", no_personal(m))
    ev = events(ref, "Applied again")
    record("first application's history notes it (without the address)",
           len(ev) == 1 and "same post" in ev[0]["detail"] and "@" not in ev[0]["detail"], ev)

    # Resending the very same submission (the plugin retries): same reply, no new email or note.
    clear_mail()
    s3, m3 = resend(rec)
    record("a retry of the same duplicate gets the same reply", s3 == 200 and m3.get("status") == "duplicate", m3)
    flush()
    time.sleep(2)
    record("…and no second email", len(inbox(email, count=1, timeout=4)) == 0)
    record("…and no second note", len(events(ref, "Applied again")) == 1)

    # A different post is allowed.
    clear_mail()
    rec2, status, msg = apply(email, job=OTHER_JOB)
    record("same email, different post: accepted", status == 200 and msg.get("status") == "created", msg.get("status"))
    ctx["other_ref"] = rec2["reference"]

    # "Also applied for" on the applicant page.
    s, view = get_json(b[ADMIN], "get_applicant", reference=ref)
    also = (view or {}).get("also_applied") or []
    record("applicant page shows \"Also applied for\" the other post",
           s == 200 and [a["reference"] for a in also] == [rec2["reference"]] and also[0]["stage"], also)
    s, view = get_json(b[AUDITOR], "get_applicant", reference=ref)
    record("Auditor's view has no contact section, so no \"Also applied for\"",
           s == 200 and "also_applied" not in view if "candidate" not in view else True, sorted(view or {}))

    # Rejected recently: still a duplicate. Rejected 7 months ago: allowed.
    site("""frappe.db.set_value('Job Applicant', frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name'),
{'hr_stage': 'Rejected', 'hr_stage_since': frappe.utils.add_days(frappe.utils.now_datetime(), -30)}, update_modified=False)
frappe.db.commit()""", r=ref)
    _rec, status, msg = apply(email)
    record("rejected 1 month ago: applying again is still a duplicate", msg.get("status") == "duplicate", msg.get("status"))
    site("""frappe.db.set_value('Job Applicant', frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name'),
'hr_stage_since', frappe.utils.add_months(frappe.utils.now_datetime(), -7), update_modified=False)
frappe.db.commit()""", r=ref)
    rec4, status, msg = apply(email)
    record("rejected 7 months ago: a new application is accepted", msg.get("status") == "created", msg.get("status"))
    ctx["third_ref"] = rec4["reference"]


_sent = {}


def resend(rec):
    raw = _sent.get(rec["submission_uuid"])
    if raw is None:
        return None, {}
    status, body = send(raw)
    return status, (body or {}).get("message") or {}


def test_stage_emails(ctx, b):
    print("\n## Stage emails (only when HR ticks the box)")
    email = new_email()
    rec, status, _m = apply(email)
    ref = rec["reference"]
    inbox(email)  # the "received" one
    clear_mail()
    site("""frappe.db.set_value('Job Applicant', frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name'),
'hr_stage', 'Under review', update_modified=False)
frappe.db.commit()""", r=ref)
    s, view = get_json(b[ADMIN], "get_applicant", reference=ref)
    record("screen is told which moves can send an email",
           s == 200 and view["stage_options"]["email_moves"] == ["Shortlisted", "Rejected"], view and view["stage_options"])

    before = len(queue(ref))  # the "received" email
    s, _m = move(b[ADMIN], ref, "Shortlisted", "Under review", send_email="0")
    flush()
    time.sleep(2)
    record("box not ticked: no email", s == 200 and not inbox(email, timeout=3) and len(queue(ref)) == before, s)
    reset_stage(ref, "Under review")
    s, _m = move(b[ADMIN], ref, "Shortlisted", "Under review", send_email="1")
    msgs = inbox(email)
    record("box ticked: \"shortlisted\" email sent", s == 200 and len(msgs) == 1
           and msgs[0]["subject"].startswith("Your application has been shortlisted") and ref in msgs[0]["subject"],
           [m["subject"] for m in msgs])
    record("…with no personal details", bool(msgs) and no_personal(msgs[0]))
    clear_mail()

    s, _m = move(b[MANAGER], ref, "Rejected", "Shortlisted", reason=REASON, send_email="1")
    q = queue(ref)
    held = [r for r in q if r["status"] == "Not Sent" and r["held_minutes"] > 100]
    record("reject with the box ticked: \"not selected\" email held about 2 hours",
           s == 200 and len(held) == 1 and 115 <= held[0]["held_minutes"] <= 120, q)
    flush()
    time.sleep(2)
    record("…and not sent straight away", not inbox(email, timeout=3))
    ev = events(ref, "Email held")
    record("history: \"Email held: Not selected (sends at HH:MM unless undone)\"",
           len(ev) == 1 and ev[0]["detail"].startswith("Not selected (sends at "), ev)
    s, m = move(b[ADMIN], ref, "undo", "Rejected", details="Rejected by mistake")
    record("undo the rejection: the held email is withdrawn",
           s == 200 and [r for r in queue(ref) if r["status"] == "Not Sent"] == [], (s, m, queue(ref)))
    record("history: \"Email withdrawn\"", [e["detail"] for e in events(ref, "Email withdrawn")]
           == ["Not selected (rejection undone)"])

    st = applicant(ref)["hr_stage"]
    s, _m = move(b[ADMIN], ref, "Rejected", st, reason=REASON, send_email="0")
    record("reject with the box not ticked: nothing queued", s == 200 and
           [r for r in queue(ref) if r["status"] == "Not Sent"] == [], queue(ref))
    move(b[ADMIN], ref, "undo", "Rejected", details="test reset")

    st = applicant(ref)["hr_stage"]
    s, _m = move(b[ADMIN], ref, "Rejected", st, reason=REASON, send_email="1")
    # Let the 2 hours pass: the held email then goes out, without the reason.
    site("""name = frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name')
frappe.db.sql("update `tabEmail Queue` set send_after = now() - interval 1 minute where reference_doctype = 'Job Applicant' and reference_name = %s and status = 'Not Sent'", name)
frappe.db.commit()""", r=ref)
    msgs = inbox(email)
    record("after 2 hours the \"not selected\" email goes out", len(msgs) == 1 and ref in msgs[0]["subject"],
           [m["subject"] for m in msgs])
    if msgs:
        record("…and never gives the reason", REASON not in msgs[0]["text"] and "experience" not in msgs[0]["text"].lower())
        record("…with no personal details", no_personal(msgs[0]))
    clear_mail()

    # Offer sent (from Selected).
    email2 = new_email()
    rec2, _s, _m = apply(email2)
    inbox(email2)
    clear_mail()
    site("""frappe.db.set_value('Job Applicant', frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name'),
'hr_stage', 'Selected', update_modified=False)
frappe.db.commit()""", r=rec2["reference"])
    s, view = get_json(b[ADMIN], "get_applicant", reference=rec2["reference"])
    record("from Selected, the screen offers the email for \"Offer sent\" and \"Rejected\"",
           view["stage_options"]["email_moves"] == ["Offer sent", "Rejected"], view["stage_options"]["email_moves"])
    s, _m = move(b[ADMIN], rec2["reference"], "Offer sent", "Selected", send_email="1")
    msgs = inbox(email2)
    record("\"Offer sent\" with the box ticked: offer email sent",
           s == 200 and len(msgs) == 1 and msgs[0]["subject"].startswith("Offer for the post of"), [m["subject"] for m in msgs])

    # Roles without stage buttons cannot trigger an email by calling the method.
    for role in (INTERVIEWER, AUDITOR):
        s, _m = move(b[role], rec2["reference"], "Joined", "Offer sent", send_email="1")
        record(f"{role} cannot move or send emails", s in (403, 404), s)


def test_saved_filters(b):
    print("\n## Saved filters")
    site("frappe.db.delete('Hiring Saved Filter', {'user': ['in', P['u']]})\nfrappe.db.commit()",
         u=list(USERS.values()))
    s, m = post(b[ADMIN], "save_filter", {"label": "TGT with CTET", "filters": json.dumps(
        {"job": JOB, "teaching": "both", "exp_min": "2", "stage": "active", "sort": "applied", "order": "desc"})})
    record("HR Admin saves a filter", s == 200 and [f["label"] for f in m["filters"]] == ["TGT with CTET"], (s, m))
    saved = m["filters"][0] if s == 200 else {}
    record("only the real choices are kept (defaults dropped)",
           saved.get("filters") == {"job": JOB, "teaching": "both", "exp_min": "2"}, saved.get("filters"))
    s, m = get_json(b[MANAGER], "list_saved_filters")
    record("another person does not see it", s == 200 and m["filters"] == [], m)
    s, _m = post(b[MANAGER], "delete_filter", {"id": saved.get("id")})
    record("another person cannot delete it", s == 404, s)
    s, m = get_json(b[ADMIN], "list_saved_filters")
    record("the owner still has it", s == 200 and len(m["filters"]) == 1 and m["limit"] == 20, m)
    s, m = post(b[ADMIN], "save_filter", {"label": "TGT with CTET", "filters": json.dumps({"teaching": "bed"})})
    record("saving under the same name replaces it", s == 200 and len(m["filters"]) == 1
           and m["filters"][0]["filters"] == {"teaching": "bed"}, m)
    # A filter saved before 2026-12-04, with the old separate CTET and B.Ed. keys.
    site("frappe.get_doc({'doctype': 'Hiring Saved Filter', 'user': P['u'], 'label': 'Old teachers',"
         " 'filters': '{\"ctet\": \"yes\", \"bed\": \"yes\", \"exp_min\": \"3\"}'}).insert(ignore_permissions=True)\n"
         "frappe.db.commit()", u=USERS[ADMIN])
    s, m = get_json(b[ADMIN], "list_saved_filters")
    old = next((f for f in (m.get("filters") or []) if f["label"] == "Old teachers"), {})
    record("a filter saved with the old CTET + B.Ed. choices comes back as Teaching qualifications: Both",
           s == 200 and old.get("filters") == {"teaching": "both", "exp_min": "3"}, old)
    s, m = post(b[ADMIN], "delete_filter", {"id": old.get("id")})
    record("  ...and can still be deleted", s == 200, s)
    s, m = post(b[AUDITOR], "save_filter", {"label": "Mine", "filters": json.dumps({"talent": "yes"})})
    record("Auditor (has the Applications screen) can keep own filters", s == 200, s)

    for label, filters, why in (
        ("", {"teaching": "ctet"}, "no name"),
        ("x" * 61, {"teaching": "ctet"}, "name over 60 characters"),
        ("Call 98765 43210", {"teaching": "ctet"}, "phone number in the name"),
        ("Bad", {"teaching": "maybe"}, "bad value"),
        ("Bad", {"ctet": "yes"}, "old CTET key"),
        ("Bad", {"owner": "x"}, "unknown key"),
        ("Bad", {"page": "2"}, "page is not saved"),
        ("Bad", ["ctet"], "not an object"),
        ("Bad", "not json{", "not JSON"),
        ("Bad", {"stage": "Hacked"}, "unknown stage"),
    ):
        raw = filters if isinstance(filters, str) else json.dumps(filters)
        s, _m = post(b[ADMIN], "save_filter", {"label": label, "filters": raw})
        record(f"refused: {why}", s == 417, s)

    s, _m = post(b[INTERVIEWER], "save_filter", {"label": "x", "filters": "{}"})
    record("Interviewer (no Applications screen) cannot save", s == 403, s)
    s, _m = get_json(b[INTERVIEWER], "list_saved_filters")
    record("Interviewer cannot list", s == 403, s)
    s, _m = get_json(b[ADMIN], "save_filter", label="x", filters="{}")
    record("saving needs POST (GET refused)", s in (403, 405), s)
    s, _m = post(b[ADMIN], "save_filter", {"label": "x", "filters": "{}"}, csrf="")
    record("saving needs the CSRF token", s in (400, 403), s)

    for i in range(19):
        post(b[ADMIN], "save_filter", {"label": f"Filter {i:02d}", "filters": json.dumps({"exp_min": str(i)})})
    s, m = get_json(b[ADMIN], "list_saved_filters")
    record("up to 20 can be saved", s == 200 and len(m["filters"]) == 20, len(m["filters"]))
    s, msg = post(b[ADMIN], "save_filter", {"label": "One too many", "filters": "{}"})
    record("the 21st is refused with a clear message", s == 417 and "up to 20" in (msg or ""), (s, msg))
    s, m = post(b[ADMIN], "save_filter", {"label": "Filter 05", "filters": json.dumps({"exp_min": "9"})})
    record("replacing one at the limit still works", s == 200 and len(m["filters"]) == 20, s)
    first = m["filters"][0]["id"]
    s, m = post(b[ADMIN], "delete_filter", {"id": first})
    record("the owner deletes one", s == 200 and len(m["filters"]) == 19 and first not in [f["id"] for f in m["filters"]], s)
    s, _m = post(b[ADMIN], "delete_filter", {"id": "does-not-exist"})
    record("deleting an unknown filter: not found", s == 404, s)
    site("frappe.db.delete('Hiring Saved Filter', {'user': ['in', P['u']]})\nfrappe.db.commit()", u=list(USERS.values()))


def test_talent_filter(b):
    print("\n## Talent pool filter")
    counts = site("""result = {k: frappe.db.sql("select count(*) from `tabJob Applicant` where left(reference_number, 4) = 'SQF-' and coalesce(talent_pool_consent, 0) = %s", v)[0][0] for k, v in (('yes', 1), ('no', 0))}""")
    s_all, all_ = get_json(b[ADMIN], "list_applications", stage="all")
    s_y, yes = get_json(b[ADMIN], "list_applications", stage="all", talent="yes")
    s_n, no = get_json(b[ADMIN], "list_applications", stage="all", talent="no")
    record("\"agreed to be kept on file\" filter matches the database",
           s_y == 200 and yes["total"] == counts["yes"] and no["total"] == counts["no"]
           and yes["total"] + no["total"] == all_["total"], (yes and yes["total"], no and no["total"], counts))
    s, _m = get_json(b[ADMIN], "list_applications", talent="maybe")
    record("a bad talent-pool value is refused", s == 417, s)


def test_system_name(ctx, b):
    print("\n## History wording")
    s, view = get_json(b[ADMIN], "get_applicant", reference=ctx["ref"])
    by = {h["event"]: h["by"] for h in (view or {}).get("history") or [] if h["event"] in ("Email sent", "Applied again")}
    record("emails and notes made by the website delivery show \"System\", not the account name",
           s == 200 and set(by.values()) == {"System"}, by)


CLEANUP = r"""
for email in P['emails']:
    for name in frappe.db.sql_list('select name from `tabJob Applicant` where lower(email_id) = lower(%s)', email):
        for doctype in ('Hiring Event', 'Hiring Note', 'Hiring Document', 'Application Record'):
            frappe.db.delete(doctype, {'applicant': name})
        frappe.db.delete('Email Queue', {'reference_doctype': 'Job Applicant', 'reference_name': name})
        for f in frappe.get_all('File', filters={'attached_to_doctype': 'Job Applicant', 'attached_to_name': name}, pluck='name'):
            frappe.delete_doc('File', f, force=True, ignore_permissions=True)
        frappe.delete_doc('Job Applicant', name, force=True, ignore_permissions=True)
frappe.db.commit()
"""


def main():
    import test_ingest_e2e as ingest

    # Keep each raw request so the "plugin retry" test can resend it exactly.
    original = ingest.build_body

    def keep(record_, files, payload=None):
        raw = original(record_, files, payload=payload)
        _sent[record_["submission_uuid"]] = raw
        return raw
    global build
    build = keep

    try:
        mail("/api/v1/messages?limit=1")
    except Exception as exc:  # noqa: BLE001
        print(f"Mailpit not reachable: {exc}")
        return 1
    clear_mail()
    ctx = {}
    try:
        b = {role: signed_in(role) for role in (ADMIN, MANAGER, INTERVIEWER, AUDITOR)}
        for test in (test_settings, lambda: test_received(ctx), lambda: test_duplicates(ctx, b),
                     lambda: test_system_name(ctx, b), lambda: test_stage_emails(ctx, b),
                     lambda: test_saved_filters(b), lambda: test_talent_filter(b)):
            try:
                test()
            except Exception as exc:  # report and continue
                import traceback
                traceback.print_exc()
                record("test group ran to completion", False, repr(exc)[:300])
    finally:
        site(CLEANUP, emails=created_emails)
        clear_mail()
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
