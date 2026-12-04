#!/usr/bin/env python3
"""Checkpoint 8: clearing out old applications (local Docker only, fake data only).

What is checked, through the API and the database:
  - The nightly clean-out deletes rejected applications after 12 months, or
    24 months for the talent pool; it leaves younger ones, undecided ones and
    joined ones alone; undecided ones over 12 months are only listed.
  - A deleted application leaves nothing behind: the application and its
    rows, files on disk and as File records, files held by the virus scan,
    notes, documents, records, interviews and feedback, queued emails,
    comments, versions, and no recycle-bin copy.
  - A file with the same content as another application's file stays on disk.
  - History stays, with the reference number only: no applicant link, no
    free-text reason, plus one "Application deleted" entry; the audit log
    shows it.
  - Deleting on request: HR Admin only (HR Manager, Interviewer, Auditor, a
    user without an HR role and a guest are refused), POST only, a reason from
    the list, the reference typed again, never someone who joined.

Run: python3 local-frappe/tests/test_hiring_retention.py
"""
import json
import secrets
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hiring_access import NO_ROLE, PASSWORD, Browser, record, results, site  # noqa: E402
from test_hiring_applications import API, get_json, signed_in  # noqa: E402
from test_hiring_interviews import ADMIN, AUDITOR, INTERVIEWER, MANAGER, post  # noqa: E402
from test_ingest_e2e import build, fake_submission, send  # noqa: E402

RUN = secrets.token_hex(3)
FAKE_NAME = "Rettest Fakeperson " + "".join(chr(ord("a") + int(c, 16) % 26) for c in RUN)
FAKE_MOBILE = "+9197" + f"{int(RUN, 16) % 10**8:08d}"
FAKE_ADDRESS = f"9 Rettest Street {RUN}"
created = {}  # key -> reference
emails = {}
_ip = [60]


def apply(key, seed):
    _ip[0] += 1
    email = f"ret.{RUN}.{key}@example.test"
    emails[key] = email
    rec, files = fake_submission(name=FAKE_NAME, email=email, mobile=FAKE_MOBILE, address_line1=FAKE_ADDRESS,
                                 ip=f"203.0.113.{_ip[0]}", seed=seed, proofs=True)
    status, body = send(build(rec, files))
    message = (body or {}).get("message") or {}
    if status != 200 or message.get("status") != "created":
        raise RuntimeError(f"could not create fake application {key}: {status} {message}")
    created[key] = message["reference"]
    return message["reference"]


def set_state(ref, stage, months_ago, talent=0):
    site("frappe.db.set_value('Job Applicant', P['r'], {'hr_stage': P['s'], 'talent_pool_consent': P['t'],"
         " 'hr_stage_since': frappe.utils.add_months(frappe.utils.now_datetime(), -P['m'])}, update_modified=False)\n"
         "frappe.db.commit()", r=ref, s=stage, m=months_ago, t=talent)


SNAPSHOT = r"""
name = P['r']
files = frappe.get_all('File', filters={'attached_to_doctype': 'Job Applicant', 'attached_to_name': name},
                       fields=['name', 'file_url', 'content_hash'])
def on_disk(url):
    return os.path.isfile(frappe.get_site_path('private', 'files', os.path.basename(url)))
ivs = frappe.get_all('Interview', filters={'job_applicant': name}, pluck='name')
result = {
    'applicant': bool(frappe.db.exists('Job Applicant', name)),
    'qual_rows': frappe.db.count('Applicant Qualification', {'parent': name}),
    'exp_rows': frappe.db.count('Applicant Experience', {'parent': name}),
    'files': [dict(f, disk=on_disk(f.file_url)) for f in files],
    'documents': frappe.db.count('Hiring Document', {'applicant': name}),
    'notes': frappe.db.count('Hiring Note', {'applicant': name}),
    'records': frappe.db.count('Application Record', {'applicant': name}),
    'interviews': ivs,
    'feedback': frappe.get_all('Interview Feedback', filters={'job_applicant': name}, pluck='name'),
    'emails': frappe.get_all('Email Queue', filters={'reference_doctype': 'Job Applicant', 'reference_name': name}, pluck='name'),
    'comments': frappe.db.count('Comment', {'reference_doctype': 'Job Applicant', 'reference_name': name}),
    'events': frappe.db.count('Hiring Event', {'applicant': name}),
}
"""


def snapshot(ref):
    return site(SNAPSHOT, r=ref)


# Interviews and feedback as HRMS stores them, the feedback submitted (as after
# a decision), plus a comment and a version row: deletion must clear all of it.
ADD_EXTRAS = r"""
name = P['r']
iv = frappe.get_doc({'doctype': 'Interview', 'job_applicant': name, 'interview_round': 'Panel',
                     'scheduled_on': frappe.utils.today(), 'from_time': '10:00:00', 'to_time': '10:30:00',
                     'interview_details': [{'interviewer': P['u']}]})
iv.flags.ignore_validate = True
iv.flags.ignore_mandatory = True
iv.flags.ignore_links = True
iv.insert(ignore_permissions=True)
fb = frappe.get_doc({'doctype': 'Interview Feedback', 'interview': iv.name, 'job_applicant': name,
                     'interviewer': P['u'], 'interview_round': 'Panel', 'result': 'Cleared',
                     'feedback': 'Fake feedback text ' + P['run']})
fb.flags.ignore_validate = True
fb.flags.ignore_mandatory = True
fb.flags.ignore_links = True
fb.insert(ignore_permissions=True)
frappe.db.set_value('Interview Feedback', fb.name, 'docstatus', 1, update_modified=False)
frappe.get_doc({'doctype': 'Version', 'ref_doctype': 'Interview', 'docname': iv.name,
                'data': json.dumps({'changed': [['status', 'Pending', 'Cleared']]})}).insert(ignore_permissions=True)
frappe.get_doc({'doctype': 'Comment', 'comment_type': 'Info', 'reference_doctype': 'Job Applicant',
                'reference_name': name, 'content': 'Fake comment ' + P['run']}).insert(ignore_permissions=True)
frappe.db.commit()
result = {'interview': iv.name, 'feedback': fb.name}
"""

# Hold one file as the virus scan does (moved to private/quarantine).
QUARANTINE = r"""
from recruitment_dashboard.hiring import documents
name = P['r']
url = frappe.db.get_value('Job Applicant', name, 'resume_attachment')
content = documents.read_file(url)
documents._quarantine(url, content)
frappe.db.set_value('Hiring Document', {'applicant': name, 'file_url': url}, 'status', 'Quarantined')
frappe.db.commit()
import hashlib
result = os.path.join(documents.quarantine_dir(), hashlib.sha256(content).hexdigest() + '.pdf.held')
"""


def exists_path(path):
    return site("result = os.path.isfile(P['p'])", p=path)


def refused(status):
    return status in (403, 404, 417)


def test_nightly(b):
    print("\n## Nightly clean-out")
    seed_shared, seed_c = 40000 + secrets.randbelow(9000), 50000 + secrets.randbelow(9000)
    a = apply("a", seed_shared)          # rejected 13 months ago: due
    bb = apply("b", seed_shared)         # same files as a; talent pool, rejected 13 months ago: kept
    c = apply("c", seed_c)               # talent pool, rejected 25 months ago: due
    d = apply("d", None)                 # rejected 11 months ago: kept
    e = apply("e", None)                 # joined 30 months ago: never deleted
    f = apply("f", None)                 # under review for 13 months: listed only
    set_state(a, "Rejected", 13)
    set_state(bb, "Rejected", 13, talent=1)
    set_state(c, "Rejected", 25, talent=1)
    set_state(d, "Rejected", 11)
    set_state(e, "Joined", 30)
    set_state(f, "Under review", 13)

    # Things an application collects while HR works on it.
    s, _m = post(b[ADMIN], "add_note", {"reference": a, "note": "Fake note " + RUN})
    record("setup: a note on application A", s == 200, s)
    s, _m = post(b[ADMIN], "reveal_personal", {"reference": a})
    record("setup: personal details revealed once (history with IP)", s == 200, s)
    s, _m = post(b[ADMIN], "regenerate_record", {"reference": c})
    record("setup: an application record PDF for C", s == 200, s)
    extras = {k: site(ADD_EXTRAS, r=ref, u="hr.interviewer@example.test", run=RUN) for k, ref in (("a", a), ("c", c))}
    held = site(QUARANTINE, r=c)
    record("setup: one of C's files held by the virus scan", exists_path(held), held)
    before = {k: snapshot(ref) for k, ref in (("a", a), ("b", bb), ("c", c))}
    record("setup: A and C each have files, interviews, feedback, a queued email and history",
           all(before[k]["files"] and before[k]["interviews"] and before[k]["feedback"] and before[k]["emails"]
               and before[k]["events"] for k in ("a", "c")), {k: {x: before[k][x] for x in ("documents", "events")}
                                                            for k in ("a", "c")})
    shared = {f_["file_url"] for f_ in before["a"]["files"]} & {f_["file_url"] for f_ in before["b"]["files"]}
    record("setup: A and B share files on disk (same content)", len(shared) >= 3, len(shared))

    # What HR Admin sees before the night.
    s, view = get_json(b[ADMIN], "get_clean_out")[:2]
    due = {r["reference"] for r in (view or {}).get("due", [])}
    und = {r["reference"] for r in (view or {}).get("undecided", [])}
    record("list: A (rejected 13 months) and C (talent pool, 25 months) are due", s == 200 and {a, c} <= due, s)
    record("list: B (talent pool, 13 months), D (11 months), E (joined), F (undecided) are not due",
           not (due & {bb, d, e, f}), due & {bb, d, e, f})
    record("list: F (undecided 13 months) is listed as undecided; E (joined) and the rejected ones are not",
           f in und and not (und & {a, bb, c, d, e}), und & {a, bb, c, d, e, f})
    record("list: the rules say 12, 24 and 12 months",
           (view or {}).get("months") == {"rejected": 12, "talent": 24, "undecided": 12}, (view or {}).get("months"))
    record("list: no names, emails or phone numbers in the reply",
           not any(x in json.dumps(view) for x in (FAKE_NAME, emails["a"], FAKE_MOBILE[-8:])))

    events_before = site("result = frappe.db.count('Hiring Event', {'applicant': ['in', P['n']]})", n=[a, c])
    deleted = site("from recruitment_dashboard.hiring.retention import run_clean_out\nresult = run_clean_out()")
    record("the nightly job ran", isinstance(deleted, int) and deleted >= 2, deleted)

    for key, ref in (("A", a), ("C", c)):
        after = snapshot(ref)
        record(f"{key}: application deleted, with its qualification and experience rows",
               not after["applicant"] and after["qual_rows"] == 0 and after["exp_rows"] == 0)
        record(f"{key}: no File records left", after["files"] == [], after["files"])
        record(f"{key}: no documents, notes or application records left",
               (after["documents"], after["notes"], after["records"]) == (0, 0, 0))
        k = key.lower()
        gone = site("result = [bool(frappe.db.exists('Interview', P['i'])), bool(frappe.db.exists('Interview Feedback', P['f'])),"
                    " frappe.db.count('Interview Detail', {'parent': P['i']}),"
                    " frappe.db.count('Version', {'ref_doctype': 'Interview', 'docname': P['i']})]",
                    i=extras[k]["interview"], f=extras[k]["feedback"])
        record(f"{key}: interview, submitted feedback, interviewers and version rows deleted", gone == [False, False, 0, 0], gone)
        record(f"{key}: queued emails deleted, with their recipient rows",
               site("result = [frappe.db.count('Email Queue', {'name': ['in', P['q']]}),"
                    " frappe.db.count('Email Queue Recipient', {'recipient': P['e']})]",
                    q=before[k]["emails"], e=emails[k]) == [0, 0])
        record(f"{key}: no comments left (including Frappe's 'Attachment Removed')", after["comments"] == 0)
        record(f"{key}: no recycle-bin copy (Deleted Document)",
               site("result = frappe.db.count('Deleted Document', {'deleted_name': ['in', P['n']]})",
                    n=[ref, extras[k]["interview"], extras[k]["feedback"]] + [x["name"] for x in before[k]["files"]]) == 0)
        hist = site("result = frappe.get_all('Hiring Event', filters={'reference_number': P['r']},"
                    " fields=['applicant', 'reason', 'event', 'user', 'detail'])", r=ref)
        record(f"{key}: history kept with the reference only (no applicant link, no reason)",
               len(hist) >= 3 and all(h["applicant"] is None and h["reason"] is None for h in hist), len(hist))
        last = [h for h in hist if h["event"] == "Application deleted"]
        record(f"{key}: one 'Application deleted' entry, by the automatic clean-out",
               len(last) == 1 and last[0]["user"] is None and "Automatic" in (last[0]["detail"] or ""), last)

    record("history rows kept: as many as before, plus one per deletion",
           site("result = frappe.db.count('Hiring Event', {'reference_number': ['in', P['n']]})", n=[a, c])
           == events_before + 2)
    c_files = [x for x in before["c"]["files"] if x["disk"]]
    record("C's own files removed from disk", c_files and not any(
        site("result = os.path.isfile(frappe.get_site_path('private', 'files', os.path.basename(P['u'])))", u=x["file_url"])
        for x in c_files), len(c_files))
    record("C's file held by the virus scan removed from the quarantine folder", not exists_path(held), held)
    b_after = snapshot(bb)
    record("B (same files as A) keeps all its files on disk",
           b_after["applicant"] and all(x["disk"] for x in b_after["files"]) and len(b_after["files"]) == len(before["b"]["files"]))
    for key, ref in (("B", bb), ("D", d), ("E", e), ("F", f)):
        record(f"{key} is still there", site("result = bool(frappe.db.exists('Job Applicant', P['r']))", r=ref))
    record("no trace of the deleted applicants' names or emails in history",
           site("result = frappe.db.sql(\"select count(*) from `tabHiring Event` where concat_ws(' ', detail, reason) like %s"
                " or concat_ws(' ', detail, reason) like %s\", ('%' + P['n'] + '%', '%' + P['e'] + '%'))[0][0]",
                n=FAKE_NAME, e=emails["a"]) == 0)

    # The HR screen and the audit log afterwards.
    s, _m = get_json(b[ADMIN], "get_applicant", {"reference": a})[:2]
    record("A's applicant page now answers 'not found'", s == 404, s)
    s, audit = get_json(b[ADMIN], "list_audit", {"reference": a})[:2]
    actions = [r["action"] for r in (audit or {}).get("rows", [])]
    record("audit log still lists A's history by reference", s == 200 and "Note added" in actions
           and "Personal details revealed" in actions and "Application deleted" in actions, actions)
    who = [r["who"] for r in (audit or {}).get("rows", []) if r["action"] == "Application deleted"]
    record("audit log shows the deletion as done by 'Automatic clean-out'", who == ["Automatic clean-out"], who)
    s, audit = get_json(b[ADMIN], "list_audit", {"kind": "deleted"})[:2]
    record("audit log filter 'Deleted applications' works", s == 200 and {a, c} <= {r["reference"] for r in audit["rows"]})
    s, view = get_json(b[ADMIN], "get_clean_out")[:2]
    log = {r["reference"]: r for r in (view or {}).get("log", [])}
    record("Settings: the deletion log lists A and C with why and by whom",
           a in log and c in log and log[a]["who"] == "Automatic clean-out" and "12 months" in log[a]["why"]
           and "talent pool" in log[c]["why"], [log.get(a), log.get(c)])
    again = site("from recruitment_dashboard.hiring.retention import due\nresult = [r.reference for r in due()]")
    record("a second run has nothing more to do for these", not ({a, c} & set(again)))
    return {"e": e, "f": f}


def test_on_request(b, ctx):
    print("\n## Deleting on request")
    g = apply("g", None)
    others = {MANAGER: b[MANAGER], INTERVIEWER: b[INTERVIEWER], AUDITOR: b[AUDITOR]}
    nobody = Browser()
    nobody.login(NO_ROLE, PASSWORD)
    nobody.csrf = ""
    guest = Browser()
    guest.csrf = ""
    for label, br in list(others.items()) + [("a user without an HR role", nobody), ("a guest", guest)]:
        s1 = get_json(br, "get_clean_out")[0]
        s2 = get_json(br, "check_deletion", {"reference": g})[0]
        s3, _m = post(br, "delete_on_request", {"reference": g, "confirm": g, "reason": "asked"})
        record(f"{label} is refused (list, check, delete)", refused(s1) and refused(s2) and refused(s3), (s1, s2, s3))
    record("  ...and the application is still there",
           site("result = bool(frappe.db.exists('Job Applicant', P['r']))", r=g))

    status, _h, _body = b[ADMIN].request(API + "delete_on_request?" + urllib.parse.urlencode(
        {"reference": g, "confirm": g, "reason": "asked"}))
    record("deleting with GET is refused", status in (403, 405, 417) or status >= 400, status)
    s, m = get_json(b[ADMIN], "check_deletion", {"reference": g})[:2]
    record("HR Admin: check shows the post and stage, and that it can be deleted",
           s == 200 and m["can_delete"] and m["job_title"] and m["stage"], m)
    record("  ...without names or contact details",
           not any(x in json.dumps(m) for x in (FAKE_NAME, emails["g"], FAKE_MOBILE[-8:])))
    s, m = get_json(b[ADMIN], "check_deletion", {"reference": ctx["e"]})[:2]
    record("HR Admin: someone who joined cannot be deleted (check says why)",
           s == 200 and not m["can_delete"] and "joined" in (m["problem"] or ""), m)
    for why, data in (
        ("no reason", {"reference": g, "confirm": g}),
        ("a reason not on the list", {"reference": g, "confirm": g, "reason": "because"}),
        ("the reference typed again does not match", {"reference": g, "confirm": ctx["f"], "reason": "asked"}),
        ("an unknown reference", {"reference": "SQF-000000-ZZZZZZ", "confirm": "SQF-000000-ZZZZZZ", "reason": "asked"}),
        ("not a reference at all", {"reference": "' or 1=1 --", "confirm": "' or 1=1 --", "reason": "asked"}),
        ("someone who joined", {"reference": ctx["e"], "confirm": ctx["e"], "reason": "asked"}),
    ):
        s, _m = post(b[ADMIN], "delete_on_request", data)
        record(f"refused: {why}", refused(s), s)
    record("  ...nothing was deleted",
           site("result = [bool(frappe.db.exists('Job Applicant', r)) for r in P['r']]", r=[g, ctx["e"], ctx["f"]])
           == [True, True, True])
    s, m = post(b[ADMIN], "delete_on_request", {"reference": g, "confirm": g, "reason": "asked"})
    record("HR Admin deletes an application on request", s == 200 and (m or {}).get("reference") == g, (s, m))
    record("  ...it is gone", not site("result = bool(frappe.db.exists('Job Applicant', P['r']))", r=g))
    entry = next((r for r in (m or {}).get("log", []) if r["reference"] == g), {})
    record("  ...the log says 'Applicant asked' and who did it",
           entry.get("why") == "Applicant asked" and entry.get("who") not in (None, "", "Automatic clean-out"), entry)
    ip = site("result = frappe.db.get_value('Hiring Event', {'reference_number': P['r'], 'event': 'Application deleted'},"
              " ['user', 'ip_address'])", r=g)
    record("  ...the audit entry has the person and IP address", ip and ip[0] == "hr.admin@example.test" and ip[1], ip)
    s, _m = post(b[ADMIN], "delete_on_request", {"reference": g, "confirm": g, "reason": "asked"})
    record("deleting the same application again: not found", s == 404, s)
    s, m = post(b[ADMIN], "delete_on_request", {"reference": ctx["f"], "confirm": ctx["f"], "reason": "other"})
    record("reason 'Other' works too (undecided application F)", s == 200, s)


CLEANUP = r"""
from recruitment_dashboard.hiring.retention import delete_application
for ref in P['refs']:
    if frappe.db.exists('Job Applicant', ref):
        frappe.db.set_value('Job Applicant', ref, 'hr_stage', 'Rejected', update_modified=False)
        delete_application(ref, 'test clean-up')
    for row in frappe.get_all('Hiring Event', filters={'reference_number': ref}, pluck='name'):
        frappe.db.delete('Hiring Event', row)
frappe.db.commit()
"""


def main():
    b = {role: signed_in(role) for role in (ADMIN, MANAGER, INTERVIEWER, AUDITOR)}
    ctx = {}
    try:
        for test in (lambda: ctx.update(test_nightly(b)), lambda: test_on_request(b, ctx)):
            try:
                test()
            except Exception as exc:  # report and continue
                import traceback
                traceback.print_exc()
                record("test group ran to completion", False, repr(exc)[:300])
    finally:
        site(CLEANUP, refs=list(created.values()))
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
