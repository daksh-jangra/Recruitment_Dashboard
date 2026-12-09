#!/usr/bin/env python3
"""Email-code sign-in and the audit log (phase 3, checkpoint 7) on the LOCAL stack.

Signs in over HTTP like the browser does and checks, through the server:
  - every account (the 4 HR roles, a user without an HR role, Administrator)
    needs the 6-digit email code after the password; the password alone
    gives no access;
  - the code email: to that person only, from "Sequoia HR", only the code;
  - a code works once, a wrong code is refused, codes expire after 5 minutes;
  - "sign in with an email link" (which skips the code) is off and refused;
  - 5 wrong tries lock the account for 10 minutes, recorded once;
  - signed out after 8 hours;
  - the audit log: who may see it, what it records (sign-ins, failures,
    lock-outs, sign-outs, reveals), reference numbers but never names or what
    an unknown visitor typed, filters, and that nobody can change it;
  - Settings > HR team: HR Admin only, nothing secret in it.

Uses one temporary fake account for the lock-out test and removes it after.
Fake data only.

Needs: the stack running and local-frappe/setup-site.sh completed.
Usage (from the project root):  python3 local-frappe/tests/test_hiring_signin_audit.py
Exit code 0 = every test passed.
"""

import json
import secrets
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from signin import _mailpit, clear_codes, latest_code, user_email  # noqa: E402
from test_hiring_access import ENV, NO_ROLE, PASSWORD, Browser, record, results, site  # noqa: E402
from test_hiring_applications import get_json as _get_json, signed_in  # noqa: E402
from test_hiring_interviews import ADMIN, AUDITOR, INTERVIEWER, MANAGER, USERS, post  # noqa: E402

RUN = secrets.token_hex(3)
LOCK_USER = f"lock.test.{RUN}@example.test"
LOCK_PASSWORD = "Lk-" + secrets.token_urlsafe(18)
UNKNOWN = f"nobody.{RUN}@example.test"
API = "/api/method/recruitment_dashboard.hiring.api."
AUDIT_FIELDS = {"at", "who", "action", "reference", "from_stage", "to_stage", "detail", "ip"}
TEAM_FIELDS = {"name", "email", "role", "active", "email_code", "last_sign_in", "locked"}


def get_json(browser, method, **params):
    status, message, _body = _get_json(browser, method, params or None)
    return status, message


def raw_get(browser, method, **params):
    status, _h, body = browser.request(API + method + ("?" + urllib.parse.urlencode(params) if params else ""))
    return status, body.decode("utf-8", "replace")


def step_one(browser, user, password):
    """Password only: returns (status, reply) without sending the code."""
    return browser.login(user, password, code=False)


def send_code(browser, otp, tmp_id):
    status, _h, body = browser.request("/api/method/login", data={"otp": otp, "tmp_id": tmp_id})
    try:
        return status, json.loads(body or b"{}")
    except ValueError:
        return status, {}


def clear_lockouts():
    """Forget wrong tries (per account and per network address) so other tests can sign in."""
    site("frappe.cache.delete_value('login_failed_count')\nfrappe.cache.delete_value('login_failed_time')\n"
         "frappe.cache.delete_keys('hiring-lock-logged:')")


def audit(browser, **filters):
    return get_json(browser, "list_audit", **filters)


# --- tests ---------------------------------------------------------------------------

def test_settings():
    print("\n## Sign-in settings")
    d = site("""import frappe.sessions
result = {'settings': {k: frappe.db.get_single_value('System Settings', k) for k in ('enable_two_factor_auth', 'two_factor_method', 'login_with_email_link', 'allow_consecutive_login_attempts', 'allow_login_after_fail', 'otp_issuer_name')},
  'expiry': frappe.sessions.get_expiry_period(),
  'roles': {r: frappe.db.get_value('Role', r, 'two_factor_auth') for r in ('All', 'Hiring Admin', 'Hiring Manager', 'Hiring Interviewer', 'Hiring Auditor', 'Administrator', 'System Manager')},
  'retention': [e.days for e in frappe.get_single('Log Settings').logs_to_clear if e.ref_doctype == 'Activity Log']}""")
    s = d["settings"]
    record("two-step sign-in on, by email code", s["enable_two_factor_auth"] == 1 and s["two_factor_method"] == "Email", s)
    record("\"sign in with an email link\" is off (it would skip the code)", s["login_with_email_link"] == 0)
    record("locked on the 5th wrong try (Frappe locks above 4), for 10 minutes",
           s["allow_consecutive_login_attempts"] == 4 and s["allow_login_after_fail"] == 600)
    record("signed out after 8 hours", d["expiry"] == "08:00:00", d["expiry"])
    record("code email named Sequoia HR", s["otp_issuer_name"] == "Sequoia HR")
    record("code required for every role (All, HR roles, Administrator)", all(d["roles"].values()), d["roles"])
    record("sign-in records kept 2 years (730 days)", d["retention"] == [730], d["retention"])


def test_code_required():
    print("\n## The password alone is not enough")
    accounts = [(role, USERS[role], PASSWORD) for role in (ADMIN, MANAGER, INTERVIEWER, AUDITOR)]
    accounts += [("No HR role", NO_ROLE, PASSWORD), ("Administrator", "Administrator", ENV["FRAPPE_ADMIN_PASSWORD"])]
    for label, user, password in accounts:
        b = Browser()
        s, reply = step_one(b, user, password)
        asked = s == 200 and (reply.get("verification") or {}).get("method") == "Email" and bool(reply.get("tmp_id"))
        record(f"{label}: password accepted, then asked for the email code", asked, (s, sorted(reply)))
        s_api, _m = get_json(b, "list_audit")
        s_page, _h, _b = b.page("/hiring")
        record(f"{label}: no access before the code (API {s_api}, page {s_page})",
               s_api in (401, 403) and s_page in (302, 401, 403), (s_api, s_page))
        if not asked:
            continue
        s, reply = send_code(b, latest_code(user), reply["tmp_id"])
        record(f"{label}: correct code signs in", s == 200 and reply.get("message") in ("Logged In", "No App"), (s, reply))


def test_code_email():
    print("\n## The code email")
    user = USERS[MANAGER]
    b = Browser()
    clear_codes(user)
    _s, reply = step_one(b, user, PASSWORD)
    found = _mailpit("/api/v1/search?query=" + urllib.parse.quote(f'to:"{user}" subject:"Login Verification Code"')
                     + "&limit=5")["messages"]
    record("exactly one code email", len(found) == 1, len(found))
    if not found:
        return
    full = _mailpit(f"/api/v1/message/{found[0]['ID']}")
    text = full.get("Text", "")
    record("sent to that person only", [t["Address"] for t in full["To"]] == [user] and not full.get("Cc")
           and not full.get("Bcc"))
    record("from Sequoia HR, subject names Sequoia HR",
           full["From"]["Name"] == "Sequoia HR" and full["Subject"] == "Login Verification Code from Sequoia HR",
           (full["From"]["Name"], full["Subject"]))
    words = set(text.lower().split())
    record("only the code: no name, password, link or other details",
           PASSWORD not in text and "http" not in text and "priya" not in words and "sharma" not in words
           and len(text) < 200, text[:120])
    record("no attachments", not full.get("Attachments"))
    # Use it so the account is not left half signed in.
    send_code(b, latest_code(user), reply["tmp_id"])


def test_code_rules():
    print("\n## Code rules")
    user = USERS[AUDITOR]
    b = Browser()
    _s, reply = step_one(b, user, PASSWORD)
    tmp_id = reply["tmp_id"]
    ttl = site("result = frappe.cache.ttl(frappe.cache.make_key(P['t'] + '_token'))", t=tmp_id)
    record("the code is valid for 5 minutes (300 s)", 280 <= ttl <= 300, ttl)
    code = latest_code(user)
    s, _r = send_code(b, code, tmp_id)
    record("correct code works", s == 200, s)
    other = Browser()
    s, _r = send_code(other, code, tmp_id)
    record("the same code cannot be used a second time", s != 200, s)
    s_api, _m = get_json(other, "list_audit")
    record("…and gives no access", s_api in (401, 403), s_api)

    b = Browser()
    _s, reply = step_one(b, user, PASSWORD)
    real = latest_code(user)
    wrong = "000000" if real != "000000" else "111111"
    s, _r = send_code(b, wrong, reply["tmp_id"])
    record("a wrong code is refused", s == 401, s)
    s, _r = send_code(b, real, reply["tmp_id"])
    record("the right code still works after one wrong try", s == 200, s)

    b = Browser()
    _s, reply = step_one(b, user, PASSWORD)
    code = latest_code(user)
    # Let 5 minutes pass: Frappe forgets the code (cache expiry); simulate by removing it.
    site("for k in ('_token', '_otp_secret', '_usr', '_pwd'):\n    frappe.cache.delete_value(P['t'] + k)", t=reply["tmp_id"])
    s, r = send_code(b, code, reply["tmp_id"])
    record("an expired code is refused (\"refresh page to retry\")", s != 200, (s, str(r)[:120]))
    clear_lockouts()


def test_email_link_off():
    print("\n## Sign in with an email link")
    b = Browser()
    s, _h, body = b.page("/login")
    record("sign-in page has no \"email link\" button", s == 200 and b'href="#login-with-email-link"' not in body, s)
    clear = urllib.parse.quote(f'to:"{USERS[ADMIN]}" subject:"Login To"')
    _mailpit(f"/api/v1/search?query={clear}", "DELETE")
    b.request("/api/method/frappe.www.login.send_login_link", data={"email": USERS[ADMIN]})
    site("import frappe.email.queue\nfrappe.email.queue.flush()\nfrappe.db.commit()")
    found = _mailpit(f"/api/v1/search?query={clear}&limit=5")["messages"]
    record("asking for a sign-in link sends nothing", found == [], len(found))
    s, _h, _b = b.request("/api/method/frappe.www.login.login_via_key?key=" + secrets.token_hex(16))
    record("signing in with a link key is refused", s != 200 or b"Logged In" not in _b, s)


def test_lockout(admin):
    print("\n## Too many wrong tries")
    site("""from frappe.utils.password import update_password
u = frappe.get_doc({'doctype': 'User', 'email': P['u'], 'first_name': 'Locktest', 'last_name': '(fake)',
                    'send_welcome_email': 0, 'user_type': 'Website User'})
u.append('roles', {'role': 'Hiring Auditor'})
u.insert(ignore_permissions=True)
update_password(P['u'], P['p'])
frappe.db.commit()""", u=LOCK_USER, p=LOCK_PASSWORD)
    try:
        b = Browser()
        statuses = [step_one(b, LOCK_USER, "wrong-" + secrets.token_hex(4))[0] for _ in range(5)]
        record("5 wrong passwords are refused", statuses == [401] * 5, statuses)
        s, reply = step_one(b, LOCK_USER, LOCK_PASSWORD)
        record("the right password is then refused: account locked", s != 200 and "locked" in json.dumps(reply), s)
        record("locked reply is 429 'too many tries', not a 500 server error", s == 429, s)
        s2, _r = step_one(Browser(), LOCK_USER, LOCK_PASSWORD)  # still locked: must not be recorded twice
        record("still locked on the next try: 429 again", s2 == 429, s2)
        s, m = audit(admin, who=LOCK_USER, kind="sign_in")
        actions = [r["action"] for r in (m or {}).get("rows", [])]
        record("audit: 5 failed sign-ins and ONE \"Account locked\"",
               actions.count("Sign-in failed") == 5 and actions.count("Account locked") == 1, actions)
        details = {r["detail"] for r in m["rows"]} if m else set()
        record("audit says why, without what was typed",
               details == {"Wrong email or password", "Too many wrong tries: locked for 10 minutes"}, details)
        s, team = get_json(admin, "get_team")
        mine = [p for p in (team or {}).get("team", []) if p["email"] == LOCK_USER]
        record("Settings > HR team shows the account as locked", len(mine) == 1 and mine[0]["locked"], mine)
    finally:
        clear_lockouts()
        site("frappe.delete_doc('User', P['u'], force=True, ignore_permissions=True)\nfrappe.db.commit()", u=LOCK_USER)


def test_audit_access(b):
    print("\n## Who can see the audit log and HR team")
    for role in (ADMIN, MANAGER, AUDITOR):
        s, m = audit(b[role])
        record(f"{role}: audit log allowed", s == 200 and m["rows"] and set(m["rows"][0]) == AUDIT_FIELDS, s)
        s, _h, _b = b[role].page("/hiring/audit")
        record(f"{role}: Audit log page opens", s == 200, s)
    for role in (INTERVIEWER, "No HR role", "Signed out"):
        s, _m = audit(b[role])
        record(f"{role}: audit log refused", s in (401, 403), s)
        s, _h, _b = b[role].page("/hiring/audit")
        record(f"{role}: Audit log page refused", s != 200, s)
    s, m = get_json(b[ADMIN], "get_team")
    record("HR Admin: HR team list allowed", s == 200 and m["team"], s)
    record("HR team list holds nothing secret (no password, code or key fields)",
           s == 200 and all(set(p) == TEAM_FIELDS for p in m["team"]), m and sorted(m["team"][0]))
    record("all 4 fake HR accounts need the email code",
           s == 200 and all(p["email_code"] for p in m["team"] if p["email"] in USERS.values())
           and {p["email"] for p in m["team"]} >= set(USERS.values()), s)
    for role in (MANAGER, INTERVIEWER, AUDITOR, "No HR role", "Signed out"):
        s, _m = get_json(b[role], "get_team")
        record(f"{role}: HR team list refused", s in (401, 403), s)
    status, _h, _b = b[ADMIN].request(API + "list_audit", data={"page": "1"},
                                      headers={"X-Frappe-CSRF-Token": b[ADMIN].csrf})
    record("audit log is read with GET only (POST refused)", status in (403, 405), status)


def test_audit_content(b):
    print("\n## What the audit log records")
    admin = b[ADMIN]
    # Personal details viewed on a fake applicant, then look for it.
    ref, name = site("""r = frappe.db.sql("select reference_number, applicant_name from `tabJob Applicant` where email_id like 'seed.%%@example.test' order by name limit 1")[0]
result = list(r)""")
    site("""frappe.db.delete('Hiring Event', {'event': 'Personal details viewed', 'applicant': frappe.db.get_value('Job Applicant', {'reference_number': P['r']}), 'user': P['u']})
frappe.db.commit()
result = True""", r=ref, u=USERS[ADMIN])
    s, _m = post(admin, "view_personal", {"reference": ref})
    s, m = audit(admin, reference=ref, kind="reveal")
    rows = (m or {}).get("rows", [])
    record("a 'Personal details viewed' line appears with person, reference and IP address",
           s == 200 and rows and rows[0]["who"] == "Anil Gupta (fake)" and rows[0]["reference"] == ref and rows[0]["ip"],
           rows[:1])
    s, _m = post(admin, "add_note", {"reference": ref, "note": "Audit test note (fake)"})
    s, m = audit(admin, reference=ref, kind="notes")
    rows = (m or {}).get("rows", [])
    record("every new history entry keeps the IP address (a note here)", s == 200 and rows and rows[0]["ip"], rows[:1])
    record("…but never the note's text", s == 200 and "Audit test note" not in json.dumps(m))
    _s, body = raw_get(admin, "list_audit", reference=ref)
    record("the applicant's name never appears in the audit log", name not in body and name.split()[0] not in body)

    s, m = audit(admin, who=USERS[MANAGER], kind="sign_in")
    record("sign-ins appear with the IP address",
           s == 200 and any(r["action"] == "Signed in" and r["ip"] for r in m["rows"]), s)

    out = signed_in(AUDITOR)
    out.request("/api/method/logout")
    s, m = audit(admin, who=USERS[AUDITOR], kind="sign_in")
    record("sign-outs appear", s == 200 and m["rows"] and m["rows"][0]["action"] == "Signed out",
           m and m["rows"][:1])

    v = Browser()
    v.login(UNKNOWN, "wrong-" + secrets.token_hex(4))
    _s, body = raw_get(admin, "list_audit", kind="sign_in")
    first = json.loads(body)["message"]["rows"][0]
    record("a failed sign-in for an unknown address shows \"Unknown account\"",
           first["who"] == "Unknown account" and first["action"] == "Sign-in failed", first)
    record("…and never what was typed", UNKNOWN not in body and RUN not in body)

    b2 = Browser()
    _s, reply = step_one(b2, USERS[INTERVIEWER], PASSWORD)
    send_code(b2, "000000" if latest_code(USERS[INTERVIEWER]) != "000000" else "111111", reply["tmp_id"])
    s, m = audit(admin, who=USERS[INTERVIEWER], kind="sign_in")
    record("a wrong code is recorded as \"Wrong or expired email code\"",
           s == 200 and m["rows"][0]["detail"] == "Wrong or expired email code", m and m["rows"][:1])
    clear_lockouts()

    print("\n## Filters")
    s, m = audit(admin, kind="sign_in")
    record("Action filter: only sign-in entries",
           s == 200 and m["rows"] and {r["action"] for r in m["rows"]} <= {"Signed in", "Signed out", "Sign-in failed",
                                                                            "Account locked"}, s)
    s, m = audit(admin, who=USERS[MANAGER])
    record("Person filter: only that person", s == 200 and {r["who"] for r in m["rows"]} == {"Priya Sharma (fake)"},
           {r["who"] for r in (m or {}).get("rows", [])})
    s, m = audit(admin, date_from="2030-01-01")
    record("Dates: nothing in the future", s == 200 and m["total"] == 0, s)
    s, m = audit(admin, reference=ref.lower())
    record("Reference filter (any letter case)", s == 200 and m["rows"] and {r["reference"] for r in m["rows"]} == {ref}, s)
    record("people and action lists offered for the filters",
           s == 200 and any(p["user"] == USERS[ADMIN] for p in m["people"]) and len(m["kinds"]) == 8, s)  # + "Deleted applications" (checkpoint 8)
    for bad, why in (({"kind": "all"}, "unknown action"), ({"reference": "1' or '1'='1"}, "bad reference"),
                     ({"date_from": "yesterday"}, "bad date"), ({"date_from": "2026-12-05", "date_to": "2026-12-01"},
                                                                 "From after To"),
                     ({"sort": "user"}, "unknown filter"), ({"page": "0"}, "bad page")):
        s, _m = audit(admin, **bad)
        record(f"refused: {why}", s == 417, s)


def test_cannot_change(b):
    print("\n## Nobody can change or delete entries")
    event = site("result = frappe.db.get_value('Hiring Event', {}, 'name')")
    activity = site("result = frappe.db.get_value('Activity Log', {'operation': 'Login'}, 'name')")
    for role in (ADMIN, AUDITOR):
        br = b[role]
        h = {"X-Frappe-CSRF-Token": br.csrf}
        for label, path, data, method in (
            ("delete a history entry", "/api/method/frappe.client.delete", {"doctype": "Hiring Event", "name": event}, None),
            ("change a history entry", "/api/method/frappe.client.set_value",
             {"doctype": "Hiring Event", "name": event, "fieldname": "detail", "value": "x"}, None),
            ("delete a sign-in entry", "/api/resource/Activity%20Log/" + urllib.parse.quote(activity), None, "DELETE"),
            ("read sign-in entries directly", "/api/resource/Activity%20Log", None, None),
            ("read history entries directly", "/api/resource/Hiring%20Event", None, None),
        ):
            s, _h, _b = br.request(path, data=data, method=method, headers=h)
            record(f"{role}: cannot {label}", s in (403, 404, 417), s)
    still = site("result = [frappe.db.exists('Hiring Event', P['e']), frappe.db.exists('Activity Log', P['a']), "
                 "frappe.db.get_value('Hiring Event', P['e'], 'detail')]", e=event, a=activity)
    record("both entries are unchanged", still[0] and still[1] and still[2] != "x", still)


def main():
    clear_lockouts()
    ctx_b = {}
    try:
        test_settings()
        test_code_required()
        test_code_email()
        test_code_rules()
        test_email_link_off()
        ctx_b = {role: signed_in(role) for role in (ADMIN, MANAGER, INTERVIEWER, AUDITOR)}
        nb = Browser()
        nb.login(NO_ROLE, PASSWORD)
        ctx_b["No HR role"] = nb
        ctx_b["Signed out"] = Browser()
        for test in (lambda: test_lockout(ctx_b[ADMIN]), lambda: test_audit_access(ctx_b),
                     lambda: test_audit_content(ctx_b), lambda: test_cannot_change(ctx_b)):
            try:
                test()
            except Exception as exc:  # report and continue
                import traceback
                traceback.print_exc()
                record("test group ran to completion", False, repr(exc)[:300])
    except Exception as exc:
        import traceback
        traceback.print_exc()
        record("test group ran to completion", False, repr(exc)[:300])
    finally:
        clear_lockouts()
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
