#!/usr/bin/env python3
"""Permission and data tests for the Applications list and applicant page
(phase 3, checkpoint 3) on the LOCAL stack.

Signs in over HTTP as each fake HR test account and checks, through the
server and not the screen:
  - the list sends only non-sensitive columns, and its filters, search,
    sorting and paging give the same answers as the database;
  - bad filter values are refused, and search text is never treated as SQL
    or as a wildcard;
  - the applicant page sends each role only its sections: the Auditor never
    receives salary or personal details; nothing personal is sent before
    Reveal;
  - Personal details load only for HR Admin and HR Manager; the view is
    recorded once per person, applicant and day (Reveal button gone 2026-12-09)
    (user, applicant, IP address); a wrong anti-forgery token is refused;
  - notes: only HR Admin and HR Manager can add them; empty, too long and
    phone-number-like notes are refused;
  - opening a New application moves it to Under review for HR Admin and
    Manager only, exactly once even when opened at the same moment;
  - the Interviewer, a user with no HR role and signed-out visitors get none
    of this data.

The test resets its own two fake applicants (seed.01 and seed.02) before
and after it runs. Fake data only.

Needs: the stack running and local-frappe/setup-site.sh completed.
Usage (from the project root):  python3 local-frappe/tests/test_hiring_applications.py
Exit code 0 = every test passed.
"""

import json
import sys
import threading
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_hiring_access import (  # noqa: E402  (shared helpers)
    ACCOUNTS,
    API,
    NO_ROLE,
    PASSWORD,
    Browser,
    record,
    results,
    site,
)

ADMIN, MANAGER, INTERVIEWER, AUDITOR = "Hiring Admin", "Hiring Manager", "Hiring Interviewer", "Hiring Auditor"
HR_VIEW = (ADMIN, MANAGER, AUDITOR)
LIST_COLUMNS = {"reference", "applicant_name", "job_title", "stage", "experience_months",
                "is_fresher", "ctet", "bed", "highest_qualification", "applied_at"}
FULL_SECTIONS = {"candidate", "personal", "qualifications", "experience", "salary",
                 "documents", "declaration", "notes", "history"}
SECTIONS = {
    ADMIN: FULL_SECTIONS,
    MANAGER: FULL_SECTIONS,
    AUDITOR: FULL_SECTIONS - {"personal", "salary"},
}
STAGES = ["New", "Under review", "Shortlisted", "Interview", "Selected", "Offer sent", "Joined", "Rejected", "On hold"]
ACTIVE = set(STAGES) - {"Joined", "Rejected"}
PERSONAL = ("date_of_birth", "phone_number", "father_husband_name", "address_line1", "city", "pin_code")
TEST_EMAILS = ("seed.01@example.test", "seed.02@example.test")


def get_json(browser, method, params=None):
    path = API + method + ("?" + urllib.parse.urlencode(params) if params else "")
    status, _h, body = browser.request(path)
    try:
        return status, json.loads(body or b"{}").get("message"), body.decode("utf-8", "replace")
    except ValueError:
        return status, None, ""


def post(browser, method, data, csrf=None):
    headers = {"X-Frappe-CSRF-Token": browser.csrf if csrf is None else csrf}
    status, _h, body = browser.request(API + method, data=data, headers=headers)
    try:
        return status, json.loads(body or b"{}").get("message")
    except ValueError:
        return status, None


def signed_in(role):
    """Signed-in browser with the session's CSRF token (from the HR page)."""
    import re

    b = Browser()
    status, _reply = b.login(ACCOUNTS[role], PASSWORD)
    if status != 200:
        raise RuntimeError(f"sign-in failed for {role}: {status}")
    page = "/hiring/interviews" if role == INTERVIEWER else "/hiring/applications"
    _s, _h, body = b.page(page)
    token = re.search(r'frappe\.csrf_token = "([0-9a-f]+)"', body.decode("utf-8", "replace"))
    b.csrf = token.group(1) if token else ""
    return b


# --- database snapshot (independent of the screen's own SQL) ---------------------

def reset_test_applicants():
    return site("""
names = frappe.get_all('Job Applicant', filters={'email_id': ['in', P['emails']]}, pluck='name')
for name in names:
    frappe.db.delete('Hiring Event', {'applicant': name})
    frappe.db.delete('Hiring Note', {'applicant': name})
    frappe.db.set_value('Job Applicant', name, {'hr_stage': 'New'}, update_modified=False)
frappe.db.commit()
result = {e: frappe.db.get_value('Job Applicant', {'email_id': e}, 'reference_number') for e in P['emails']}
""", emails=list(TEST_EMAILS))


def snapshot():
    return site("""
from datetime import timedelta
from frappe.utils import getdate, now_datetime
rows = frappe.db.sql('''
    select ja.name, ja.reference_number, ja.applicant_name, ja.job_title,
           coalesce(nullif(ja.hr_stage, ''), 'New') as stage,
           coalesce(ja.total_experience_months, 0) as months,
           date(coalesce(ja.received_at, ja.creation)) as applied,
           ja.email_id, ja.phone_number, ja.date_of_birth, ja.father_husband_name,
           ja.address_line1, ja.city, ja.pin_code, ja.current_ctc_lpa, ja.expected_ctc_lpa
    from `tabJob Applicant` ja where ja.reference_number like 'SQF-%%' ''', (), as_dict=True)
levels = {}
for parent, level in frappe.db.sql("select parent, level from `tabApplicant Qualification` where parenttype='Job Applicant'"):
    levels.setdefault(parent, set()).add(level)
out = []
for r in rows:
    lv = levels.get(r.name, set())
    out.append(dict(r, ctet='ctet' in lv, bed='bed' in lv))
legacy = frappe.db.get_value('Job Applicant', {'reference_number': ['not like', 'SQF-%']}, 'reference_number')
perms = frappe.db.sql("select parent, role from `tabDocPerm` where parent in ('Hiring Event','Hiring Note') union all select parent, role from `tabCustom DocPerm` where parent in ('Hiring Event','Hiring Note')")
today = getdate(now_datetime())
result = {'rows': out, 'legacy': legacy, 'perms': perms, 'today': str(today),
          'week_start': str(today - timedelta(days=today.weekday()))}
""")


def expected_total(snap, stage="active", q="", job="", teaching="", exp_min=None, exp_max=None, applied=""):
    today = date.fromisoformat(snap["today"])
    start = {"": None, "today": today, "week": date.fromisoformat(snap["week_start"]),
             "30days": today - timedelta(days=29)}[applied]
    count = 0
    for r in snap["rows"]:
        if stage == "active" and r["stage"] not in ACTIVE:
            continue
        if stage not in ("active", "all") and r["stage"] != stage:
            continue
        if q and q.lower() not in (r["applicant_name"] or "").lower() and q.lower() not in r["reference_number"].lower():
            continue
        if job and r["job_title"] != job:
            continue
        # Teaching qualifications: each choice is its own group, no overlap.
        if teaching and (r["ctet"], r["bed"]) != {"ctet": (True, False), "bed": (False, True),
                                                   "both": (True, True)}[teaching]:
            continue
        if exp_min is not None and r["months"] < exp_min * 12:
            continue
        if exp_max is not None and r["months"] >= (exp_max + 1) * 12:
            continue
        if start and date.fromisoformat(str(r["applied"])[:10]) < start:
            continue
        count += 1
    return count


def pii_values(rows):
    values = set()
    for r in rows:
        for key in ("email_id", "phone_number", "father_husband_name", "address_line1"):
            if r.get(key) and len(str(r[key])) > 5:
                values.add(str(r[key]))
    return values


# --- tests -------------------------------------------------------------------------

def test_tables(snap):
    print("\n## History and notes tables")
    record("no role has direct permissions on Hiring Event or Hiring Note "
           "(only our methods write them)", snap["perms"] == [], str(snap["perms"]))
    record("there are applications from the form to test with", len(snap["rows"]) >= 60, str(len(snap["rows"])))


def test_list(role, b, snap):
    label = role.replace("Hiring ", "")
    status, data, body = get_json(b, "list_applications")
    record(f"{label}: list opens", status == 200 and data is not None, str(status))
    if status != 200:
        return
    keys = set().union(*[set(r) for r in data["rows"]]) if data["rows"] else set()
    record(f"{label}: list rows have exactly the non-sensitive columns", keys == LIST_COLUMNS, str(sorted(keys ^ LIST_COLUMNS)))
    leaked = [v for v in pii_values(snap["rows"]) if v in body]
    record(f"{label}: list reply contains no emails, phone numbers, names of relatives or addresses",
           not leaked, f"{len(leaked)} values")
    record(f"{label}: list page size is 25", len(data["rows"]) == min(25, data["total"]), str(len(data["rows"])))
    record(f"{label}: default tab (all active) total matches the database",
           data["total"] == expected_total(snap), f"{data['total']} vs {expected_total(snap)}")
    tabs_ok = all(data["tabs"][s] == expected_total(snap, stage=s) for s in STAGES)
    record(f"{label}: every stage tab count matches the database", tabs_ok, str(data["tabs"]))
    record(f"{label}: legacy records without an SQF reference are not listed",
           data["tabs"]["all"] == len(snap["rows"]), f"{data['tabs']['all']} vs {len(snap['rows'])}")

    teacher = next(r for r in snap["rows"] if r["ctet"])
    some = snap["rows"][len(snap["rows"]) // 2]
    cases = [
        {"stage": "all"},
        {"stage": "Rejected"},
        {"stage": "On hold"},
        {"stage": "all", "teaching": "ctet"},
        {"stage": "all", "teaching": "bed"},
        {"stage": "all", "teaching": "both"},
        {"stage": "all", "exp_min": 2, "exp_max": 5},
        {"stage": "all", "exp_min": 0, "exp_max": 0},
        {"stage": "all", "applied": "week"},
        {"stage": "all", "applied": "30days"},
        {"stage": "all", "applied": "today"},
        {"stage": "all", "job": teacher["job_title"]},
        {"stage": "all", "q": some["applicant_name"].split()[0]},
        {"stage": "all", "q": some["reference_number"]},
        {"stage": "active", "job": teacher["job_title"], "teaching": "both", "exp_min": 1},
    ]
    bad = []
    for case in cases:
        st, d, _ = get_json(b, "list_applications", {k: v for k, v in case.items()})
        want = expected_total(snap, **case)
        if st != 200 or d["total"] != want:
            bad.append((case, st, d and d["total"], want))
    record(f"{label}: {len(cases)} filter and search combinations match the database", not bad, str(bad)[:400])

    st, d, _ = get_json(b, "list_applications", {"stage": "all", "sort": "name", "order": "asc"})
    names = [(r["applicant_name"] or "").lower() for r in d["rows"]]
    record(f"{label}: sorting by name works", st == 200 and names == sorted(names), str(names[:5]))
    st, d, _ = get_json(b, "list_applications", {"stage": "all", "sort": "experience"})
    exp = [r["experience_months"] for r in d["rows"]]
    record(f"{label}: sorting by experience (most first) works", exp == sorted(exp, reverse=True), str(exp[:5]))
    st1, p1, _ = get_json(b, "list_applications", {"stage": "all", "page": 1})
    st2, p2, _ = get_json(b, "list_applications", {"stage": "all", "page": 2})
    refs1 = {r["reference"] for r in p1["rows"]}
    refs2 = {r["reference"] for r in p2["rows"]}
    record(f"{label}: page 2 shows different applications", st2 == 200 and p2["page"] == 2 and not refs1 & refs2)
    st, d, _ = get_json(b, "list_applications", {"stage": "all", "page": 9999})
    record(f"{label}: a page past the end shows the last page", st == 200 and d["page"] == d["page_count"], str(d and d["page"]))

    refused = []
    for params in ({"sort": "email_id"}, {"sort": "date_of_birth"}, {"stage": "Hired"}, {"exp_min": "-1"},
                   {"exp_max": "abc"}, {"teaching": "maybe"}, {"ctet": "yes"}, {"bed": "no"}, {"order": "desc;drop"}, {"page": "0"},
                   {"q": "x" * 81}, {"email_id": "a@b.c"}, {"fields": '["date_of_birth"]'}):
        st, _d, _ = get_json(b, "list_applications", params)
        if st != 417:
            refused.append((params, st))
    record(f"{label}: 11 invalid or unknown filter values are refused (417)", not refused, str(refused))
    st, d, _ = get_json(b, "list_applications", {"stage": "all", "q": "' or 1=1 -- "})
    record(f"{label}: search text is never run as SQL", st == 200 and d["total"] == 0, f"{st} {d and d['total']}")
    st, d, _ = get_json(b, "list_applications", {"stage": "all", "q": "%"})
    record(f"{label}: a % in search is plain text, not a wildcard", st == 200 and d["total"] == 0, f"{st} {d and d['total']}")
    # With the real anti-forgery token, so the read-only rule itself is what refuses it.
    status, _h, _b = b.request(API + "list_applications", data={"stage": "all"},
                               headers={"X-Frappe-CSRF-Token": b.csrf})
    record(f"{label}: list refuses POST (read-only)", status in (403, 405), str(status))


def test_applicant(role, b, snap, refs):
    label = role.replace("Hiring ", "")
    target = next(r for r in snap["rows"] if r["reference_number"] == refs["seed.02@example.test"])
    other = next(r for r in snap["rows"] if r["stage"] == "Shortlisted" and r["current_ctc_lpa"])
    st, d, body = get_json(b, "get_applicant", {"reference": other["reference_number"]})
    record(f"{label}: applicant page data opens", st == 200 and d is not None, str(st))
    if st != 200:
        return
    record(f"{label}: gets exactly its sections", set(d["sections"]) == SECTIONS[role], str(sorted(d["sections"])))
    present = {s for s in FULL_SECTIONS if s in d}
    record(f"{label}: sends no data for other sections", present == SECTIONS[role], str(sorted(present ^ SECTIONS[role])))
    leaked = [k for k in PERSONAL if other.get(k) and str(other[k]) in body]
    record(f"{label}: the main applicant reply carries no personal details (they come from view_personal)", not leaked, str(leaked))
    if role == AUDITOR:
        record("Auditor: no salary values in the reply",
               '"current_ctc_lpa"' not in body and '"expected_ctc_lpa"' not in body and "salary" not in d)
        record("Auditor: Reveal and notes are not offered", d["can_reveal"] is False and d["can_add_note"] is False)
    else:
        record(f"{label}: salary matches the database", d["salary"]["current_ctc_lpa"] == other["current_ctc_lpa"],
               f"{d['salary']} vs {other['current_ctc_lpa']}")
        record(f"{label}: Reveal and notes are offered", d["can_reveal"] is True and d["can_add_note"] is True)
    record(f"{label}: candidate email is shown (decision 10)", d["candidate"]["email"] == other["email_id"])
    record(f"{label}: stage matches the database", d["stage"] == other["stage"], d["stage"])

    for desc, ref in (("unknown reference", "SQF-990101-ZZZZZZ"), ("badly formed reference", "x' or 1=1"),
                      ("legacy record by its email", snap["legacy"] or "nobody@example.invalid")):
        st, _d, _ = get_json(b, "get_applicant", {"reference": ref})
        record(f"{label}: {desc} -> 404", st == 404, str(st))
    status, _h, _b = b.request(API + "get_applicant", data={"reference": other["reference_number"]},
                               headers={"X-Frappe-CSRF-Token": b.csrf})
    record(f"{label}: applicant data refuses POST (read-only)", status in (403, 405), str(status))
    status, _h, _b = b.request(API + "mark_opened?reference=" + target["reference_number"])
    record(f"{label}: stage change refuses GET (POST only, so it needs the anti-forgery token)",
           status in (403, 405), str(status))

    status, _h, page = b.page("/hiring/applications/" + other["reference_number"])
    html = page.decode("utf-8", "replace")
    record(f"{label}: applicant page opens", status == 200 and 'data-screen="applicant"' in html, str(status))
    record(f"{label}: page title shows the reference, not the name",
           f"<title>{other['reference_number']} - Sequoia HR</title>" in html and other["applicant_name"] not in html.split("</title>")[0])
    status, _h, _p = b.page("/hiring/applications/SQF-990101-ZZZZZZ")
    record(f"{label}: unknown applicant page -> 404", status == 404, str(status))


def test_reveal_and_notes(role, b, snap, refs):
    label = role.replace("Hiring ", "")
    ref = refs["seed.02@example.test"]
    row = next(r for r in snap["rows"] if r["reference_number"] == ref)
    # Start the day afresh for this person and applicant (fake data only).
    site("""frappe.db.delete('Hiring Event', {'event': 'Personal details viewed', 'applicant': P['n'], 'user': P['u']})
frappe.db.commit()
result = True""", n=row["name"], u=ACCOUNTS.get(role, ""))
    st, _d = post(b, "view_personal", {"reference": ref}, csrf="wrong")
    record(f"{label}: personal details with a wrong anti-forgery token are refused (400)", st == 400, str(st))
    st, d = post(b, "view_personal", {"reference": ref})
    st2, d2 = post(b, "view_personal", {"reference": ref})
    after = site("""
rows = frappe.get_all('Hiring Event', filters={'event': 'Personal details viewed', 'applicant': P['n']},
                      fields=['user', 'ip_address'], order_by='creation desc')
result = {'count': len([r for r in rows if r.user == P['u']]), 'last': rows[0] if rows else None}
""", n=row["name"], u=ACCOUNTS.get(role, ""))
    if role in (ADMIN, MANAGER):
        ok = st == 200 and d["phone_number"] == row["phone_number"] and d["date_of_birth"] == str(row["date_of_birth"])
        record(f"{label}: the page gets the personal details from the database", ok, str(st))
        record(f"{label}: the view is recorded once a day, with the user and an IP address",
               after["count"] == 1 and after["last"]["user"] == ACCOUNTS[role] and bool(after["last"]["ip_address"])
               and d.get("recorded") is True and st2 == 200 and d2.get("recorded") is False,
               str(after))
        st, _d = post(b, "add_note", {"reference": ref, "note": f"Fake test note by {label}. <b>not bold</b>"})
        record(f"{label}: can add a note", st == 200, str(st))
        _s, view, _ = get_json(b, "get_applicant", {"reference": ref})
        texts = [n["note"] for n in view["notes"]]
        record(f"{label}: the note is shown, as plain text", f"Fake test note by {label}. <b>not bold</b>" in texts)
        record(f"{label}: the history records 'Note added' and the view",
               {"Note added", "Personal details viewed"} <= {h["event"] for h in view["history"]})
        record(f"{label}: the history shows no IP addresses", "ip_address" not in json.dumps(view["history"]))
        for desc, note in (("empty note", "   "), ("note over 2000 characters", "x" * 2001),
                           ("note with a phone number", "Call her on 98765 43210 tomorrow")):
            st, _d = post(b, "add_note", {"reference": ref, "note": note})
            record(f"{label}: {desc} is refused (417)", st == 417, str(st))
    else:
        record(f"{label}: personal details are refused (403)", st == 403 and st2 == 403, str(st))
        record(f"{label}: a refused request records nothing", after["count"] == 0, str(after))
        st, _d = post(b, "add_note", {"reference": ref, "note": "Fake note"})
        record(f"{label}: adding a note is refused (403)", st == 403, str(st))


def test_auto_review(refs):
    print("\n## Opening a New application (decision 6)")
    ref1, ref2 = refs["seed.01@example.test"], refs["seed.02@example.test"]

    def stage_and_moves(ref):
        return site("""
name = frappe.db.get_value('Job Applicant', {'reference_number': P['r']}, 'name')
result = {'stage': frappe.db.get_value('Job Applicant', name, 'hr_stage'),
          'moves': frappe.db.count('Hiring Event', {'applicant': name, 'event': 'Stage changed'})}
""", r=ref)

    auditor = signed_in(AUDITOR)
    st, d = post(auditor, "mark_opened", {"reference": ref1})
    now = stage_and_moves(ref1)
    record("Auditor opening a New application leaves it New, with nothing recorded",
           st == 200 and now == {"stage": "New", "moves": 0}, f"{st} {now}")

    admin = signed_in(ADMIN)
    st, d = post(admin, "mark_opened", {"reference": ref1}, csrf="wrong")
    record("opening with a wrong anti-forgery token changes nothing (400)",
           st == 400 and stage_and_moves(ref1)["stage"] == "New", str(st))
    st, d = post(admin, "mark_opened", {"reference": ref1})
    now = stage_and_moves(ref1)
    record("HR Admin opening it moves it to Under review, recorded once",
           st == 200 and d["moved"] and now == {"stage": "Under review", "moves": 1}, f"{st} {d} {now}")
    st, d = post(admin, "mark_opened", {"reference": ref1})
    record("opening it again records nothing more", st == 200 and not d["moved"] and stage_and_moves(ref1)["moves"] == 1)
    _s, view, _ = get_json(admin, "get_applicant", {"reference": ref1})
    moves = [h for h in view["history"] if h["event"] == "Stage changed"]
    record("the history shows New -> Under review by the HR Admin",
           len(moves) == 1 and moves[0]["from_stage"] == "New" and moves[0]["to_stage"] == "Under review"
           and moves[0]["by"] == "Anil Gupta (fake)" and view["stage_by"] == "Anil Gupta (fake)", str(moves))

    managers = [signed_in(MANAGER) for _ in range(5)]
    replies = []

    def open_it(browser):
        replies.append(post(browser, "mark_opened", {"reference": ref2}))

    threads = [threading.Thread(target=open_it, args=(m,)) for m in managers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    now = stage_and_moves(ref2)
    record("5 HR Managers opening it at the same moment: one move, recorded once",
           now == {"stage": "Under review", "moves": 1} and sum(1 for _s, d in replies if d and d.get("moved")) == 1,
           f"{now} {replies}")


def walk_list(b, params):
    """Every reference in the Applications list for these filters, page by page."""
    refs, page = [], 1
    while True:
        st, d, _ = get_json(b, "list_applications", dict(params, page=page))
        if st != 200:
            raise RuntimeError(f"list failed: {st}")
        refs += [r["reference"] for r in d["rows"]]
        if page >= d["page_count"]:
            return refs
        page += 1


def test_standard_cv(role, b, snap, refs):
    """Standard CV page and Previous / Next (2026-12-07)."""
    label = role.replace("Hiring ", "")
    target = next(r for r in snap["rows"] if r["reference_number"])
    ref = target["reference_number"]
    status, _h, page = b.page(f"/hiring/applications/{ref}/cv")
    html = page.decode("utf-8", "replace")
    record(f"{label}: Standard CV page opens", status == 200 and 'data-screen="cv"' in html, str(status))
    record(f"{label}: Standard CV page title shows the reference, not the name",
           f"<title>{ref} - Sequoia HR</title>" in html and target["applicant_name"] not in html.split("</title>")[0])
    record(f"{label}: Standard CV page itself carries no applicant data (it comes from get_applicant)",
           target["applicant_name"] not in html and (target.get("email_id") or "@@") not in html)
    status, _h, _p = b.page("/hiring/applications/SQF-990101-ZZZZZZ/cv")
    record(f"{label}: unknown Standard CV page -> 404", status == 404, str(status))
    status, _h, page = b.page(f"/hiring/applications/{ref}")
    record(f"{label}: applicant page has the Standard CV button",
           f'href="/hiring/applications/{ref}/cv"' in page.decode("utf-8", "replace"))

    # Previous / Next must walk exactly the list HR sees, in the same order.
    for params in ({"stage": "all", "sort": "name", "order": "asc"}, {"stage": "active"},
                   {"stage": "all", "job": "tgt-math", "sort": "experience"}):
        order = walk_list(b, params)
        picks = sorted({0, len(order) // 2, len(order) - 1}) if order else []
        bad = []
        for i in picks:
            st, n, _ = get_json(b, "list_neighbours", dict(params, reference=order[i]))
            want = {"position": i + 1, "total": len(order),
                    "previous": order[i - 1] if i else None,
                    "next": order[i + 1] if i + 1 < len(order) else None}
            if st != 200 or n != want:
                bad.append((i, st, n, want))
        record(f"{label}: Previous / Next matches the list order ({params})", order and not bad, str(bad)[:300])
    st, n, _ = get_json(b, "list_neighbours", {"stage": "Joined", "q": "zz-nobody-zz", "reference": ref})
    record(f"{label}: an applicant not in the list gets no Previous / Next",
           st == 200 and n == {"position": None, "total": 0, "previous": None, "next": None}, f"{st} {n}")
    st, n, _ = get_json(b, "list_neighbours", {"stage": "all"})
    record(f"{label}: Previous / Next without a reference is refused", st in (404, 417), str(st))
    st, n, _ = get_json(b, "list_neighbours", {"stage": "nonsense", "reference": ref})
    record(f"{label}: Previous / Next with a bad filter is refused (417)", st == 417, str(st))
    st, n, _ = get_json(b, "list_neighbours", {"surname": "x", "reference": ref})
    record(f"{label}: Previous / Next with an unknown filter is refused (417)", st == 417, str(st))
    st, n, body = get_json(b, "list_neighbours", {"stage": "all", "reference": ref})
    record(f"{label}: Previous / Next sends only positions and references",
           st == 200 and set(n) == {"position", "total", "previous", "next"} and "@" not in body, body[:200])
    status, _ = post(b, "list_neighbours", {"stage": "all", "reference": ref})
    record(f"{label}: Previous / Next refuses POST (read-only)", status in (403, 405), str(status))


def test_refused(refs):
    print("\n## Interviewer, no-role user and signed-out visitor")
    ref = refs["seed.01@example.test"]
    calls = (("GET", "list_applications", {}), ("GET", "get_applicant", {"reference": ref}),
             ("POST", "mark_opened", {"reference": ref}), ("POST", "view_personal", {"reference": ref}),
             ("POST", "add_note", {"reference": ref, "note": "x"}),
             ("GET", "list_neighbours", {"reference": ref, "stage": "all"}))
    interviewer = signed_in(INTERVIEWER)
    no_role = Browser()
    no_role.login(NO_ROLE, PASSWORD)
    for who, b in (("Interviewer", interviewer), ("no-role user", no_role), ("signed-out visitor", Browser())):
        bad = []
        for method, name, params in calls:
            if method == "GET":
                st, _d, _ = get_json(b, name, params)
            else:
                st, _d = post(b, name, params)
            if st not in (401, 403):
                bad.append((name, st))
        record(f"{who}: all 6 application methods refused", not bad, str(bad))
    status, _h, _b = interviewer.page("/hiring/applications/" + ref)
    record("Interviewer: applicant page -> 403", status == 403, str(status))
    status, _h, _b = interviewer.page("/hiring/applications/" + ref + "/cv")
    record("Interviewer: Standard CV page -> 403", status == 403, str(status))
    status, _h, _b = no_role.page("/hiring/applications/" + ref + "/cv")
    record("no-role user: Standard CV page -> 403", status == 403, str(status))
    status, headers, _b = Browser().page("/hiring/applications/" + ref + "/cv")
    record("signed-out visitor: Standard CV page -> sign-in", status in (301, 302, 303) and "/login" in str(headers), str(status))
    for doctype in ("Hiring%20Event", "Hiring%20Note"):
        status, _h, _b = signed_in(ADMIN).request(f"/api/resource/{doctype}")
        record(f"HR Admin: REST access to {urllib.parse.unquote(doctype)} refused", status == 403, str(status))


def main():
    if len(PASSWORD) < 16:
        print("HIRING_TEST_PASSWORD missing in local-frappe/.env: run init-env.sh and setup-site.sh")
        return 1
    refs = reset_test_applicants()
    if not all(refs.values()):
        print("Fake applicants seed.01/seed.02 missing: run local-frappe/setup-site.sh")
        return 1
    try:
        snap = snapshot()
        test_tables(snap)
        for role in HR_VIEW:
            print(f"\n## {role.replace('Hiring ', '')}")
            b = signed_in(role)
            for test in (lambda: test_list(role, b, snap), lambda: test_applicant(role, b, snap, refs),
                         lambda: test_reveal_and_notes(role, b, snap, refs),
                         lambda: test_standard_cv(role, b, snap, refs)):
                try:
                    test()
                except Exception as exc:  # report and continue
                    record(f"{role}: test group ran to completion", False, repr(exc)[:300])
        for test in (lambda: test_auto_review(refs), lambda: test_refused(refs)):
            try:
                test()
            except Exception as exc:
                record("test group ran to completion", False, repr(exc)[:300])
    finally:
        reset_test_applicants()
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
