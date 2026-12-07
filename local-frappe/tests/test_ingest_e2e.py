#!/usr/bin/env python3
"""End-to-end and security tests for the ingest endpoint on the LOCAL stack.

Sends real signed requests to http://127.0.0.1:$FRAPPE_HTTP_PORT and checks
the results inside the site (database rows, private files, permissions).
Every test states the REQUIRED behaviour; a FAIL is a defect to fix, not a
broken test. Fake data only; every run uses new random identifiers.

Needs: the stack running and local-frappe/setup-site.sh completed.
Usage (from the project root):  python3 local-frappe/tests/test_ingest_e2e.py
Exit code 0 = every test passed.
"""

import hashlib
import hmac
import http.cookiejar
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
STACK = HERE.parent
ROOT = STACK.parent
ROOT = STACK.parent
sys.path.insert(0, str(ROOT / "ops"))
sys.path.insert(0, str(HERE))
from build_ingest_example import (  # noqa: E402
    BOUNDARY,
    build_body,
    fake_png,
    fake_submission,
    file_entry,
    make_pdf,
    payload_bytes,
)


def load_env():
    env = {}
    for line in (STACK / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


ENV = load_env()
BASE = f"http://127.0.0.1:{ENV['FRAPPE_HTTP_PORT']}"
URL = BASE + "/api/method/recruitment_dashboard.api.ingest"
SECRET = ENV["RECRUITMENT_INGEST_HMAC_SECRET"].encode()
SITE = ENV["FRAPPE_SITE_NAME"]
RUN = secrets.token_hex(3)
JOB = "tgt-math"

# Distinctive fake values, searched for in logs afterwards.
PII_NAME = "Zqxfake Testperson " + "".join(chr(ord("a") + int(c, 16) % 26) for c in RUN)
PII_MOBILE = "+919" + f"{int(RUN, 16) % 10**9:09d}"  # unique per run
PII_ADDRESS = f"77 Zqxfake Lane {RUN}"

results = []


def record(name, passed, detail=""):
    results.append((name, passed))
    print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""), flush=True)


# --- request helpers -----------------------------------------------------------

def submission(ip="203.0.113.10", job=JOB, extra_files=()):
    """A new fake application as the plugin's outbox stores it."""
    email = f"fake.{secrets.token_hex(4)}@example.test"
    return fake_submission(job_id=job, name=PII_NAME, email=email, mobile=PII_MOBILE,
                           address_line1=PII_ADDRESS, ip=ip, extra_files=extra_files)


def with_file(record_, files, index, content):
    """Replace one file's bytes and keep the manifest consistent."""
    entry = dict(files[index][0], size=len(content), sha256=hashlib.sha256(content).hexdigest())
    files[index] = (entry, content)
    record_["files"][index] = entry


def build(record_, files, payload=None):
    return build_body(record_, files, payload=payload)


def sign(raw, timestamp=None):
    ts = str(int(time.time()) if timestamp is None else timestamp)
    return ts, hmac.new(SECRET, ts.encode() + b"." + raw, hashlib.sha256).hexdigest()


def send(raw, timestamp=None, signature=None, method="POST", url=URL):
    ts, sig = sign(raw, timestamp)
    headers = {
        "Content-Type": f"multipart/form-data; boundary={BOUNDARY}",
        "Accept": "application/json",
        "X-Recruitment-Timestamp": ts,
        "X-Recruitment-Signature": signature or sig,
    }
    req = urllib.request.Request(url, data=raw if method == "POST" else None, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = resp.read()
            return resp.status, json.loads(body or b"{}")
    except urllib.error.HTTPError as err:
        body = err.read()
        try:
            return err.code, json.loads(body or b"{}")
        except ValueError:
            return err.code, {"raw": body[:200].decode("utf-8", "replace")}


# --- in-site helpers (run inside the backend container) ---------------------------

def site(code, **params):
    """Run Python inside the site as Administrator; `result` is returned."""
    script = (
        "import json, os, frappe\n"
        "os.chdir('/home/frappe/frappe-bench/sites')\n"
        f"frappe.init(site={SITE!r}, sites_path='.')\n"
        "frappe.connect()\n"
        f"P = json.loads({json.dumps(json.dumps(params))})\n"
        "result = None\n"
        "try:\n"
        + "".join("    " + line + "\n" for line in code.strip().splitlines())
        + "    frappe.db.commit()\n"
        "finally:\n"
        "    frappe.destroy()\n"
        "print('@@RESULT@@' + json.dumps(result, default=str))\n"
    )
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "env/bin/python", "-"],
        cwd=STACK, input=script.encode(), capture_output=True, check=False,
    )
    for line in reversed(out.stdout.decode().splitlines()):
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    raise RuntimeError("site helper failed: " + out.stderr.decode()[-800:])


def applicants_with_uuid(submission_uuid):
    return site(
        "result = frappe.get_all('Job Applicant', filters={'submission_uuid': P['u']},"
        " fields=['name', 'reference_number'])",
        u=submission_uuid,
    )


# --- tests -----------------------------------------------------------------------

def reply_has_pii(body):
    text = json.dumps(body)
    return any(m in text for m in (PII_NAME, PII_MOBILE, PII_ADDRESS, "@example.test"))


def test_contract():
    print("\n## Ingest contract (sqf-outbox-v1, docs/ingest_api.md)")
    rec, files = submission()
    raw = build(rec, files)
    status, body = send(raw)
    msg = body.get("message") or {}
    want = {"submission_uuid": rec["submission_uuid"], "reference": rec["reference"]}
    record("valid signed request in the plugin's outbox format is accepted",
           status == 200 and msg == {**want, "status": "created"}, f"HTTP {status} {msg}")
    status2, body2 = send(raw)  # exact replay
    record("replaying it returns the same UUID and reference, marked duplicate",
           status2 == 200 and body2.get("message") == {**want, "status": "duplicate"}, f"HTTP {status2}")
    rows = applicants_with_uuid(rec["submission_uuid"])
    record("only one applicant exists for that submission", len(rows) == 1, f"{len(rows)} rows")

    stored = site(
        """
name = frappe.db.get_value('Job Applicant', {'submission_uuid': P['u']}, 'name')
doc = frappe.get_doc('Job Applicant', name)
# Uploaded files only: the application record PDF (checkpoint 4, made by a
# background job after the scan) is attached to the applicant without a field.
files = frappe.get_all('File', filters={'attached_to_doctype': 'Job Applicant', 'attached_to_name': name,
                                        'attached_to_field': ['is', 'set']},
                       fields=['file_url', 'is_private', 'file_name', 'attached_to_field'])
result = {'name': name, 'ref': doc.reference_number, 'files': files, 'email': doc.email_id,
          'cv': doc.resume_attachment, 'photo': doc.applicant_photo, 'sig': doc.declaration_signature,
          'addr': [doc.address_line1, doc.address_line2, doc.city, doc.state, doc.pin_code],
          'quals': [(q.level, q.qualification, q.passing_year, q.subjects) for q in doc.qualifications],
          'exp': [(e.organization, e.from_month, e.to_month, e.current, e.total_months) for e in doc.experiences],
          'months': doc.total_experience_months, 'fresher': doc.is_fresher,
          'ctc': [doc.current_ctc_lpa, doc.expected_ctc_lpa, doc.notice_period],
          'consent': doc.talent_pool_consent, 'job': doc.job_title, 'category': doc.job_category,
          'submitted_at': str(doc.submitted_at), 'received_at': str(doc.received_at),
          'form_version': doc.form_version, 'decl': [doc.declaration_text_version, doc.declaration_accepted]}
""",
        u=rec["submission_uuid"],
    )
    record("record name and reference number are the plugin's SQF reference",
           stored["name"] == rec["reference"] and stored["ref"] == rec["reference"],
           f"name={stored['name']}")
    record("all three files stored as private files attached to the applicant",
           len(stored["files"]) == 3 and all(f["is_private"] and f["file_url"].startswith("/private/files/")
                                              for f in stored["files"]), f"{len(stored['files'])} files")
    record("CV, photo and signature are linked in their own fields",
           {f["attached_to_field"] for f in stored["files"]} == {"resume_attachment", "applicant_photo", "declaration_signature"}
           and stored["cv"] and stored["photo"] and stored["sig"])
    record("stored file names carry only the reference, no applicant data",
           all(f["file_name"].startswith(rec["reference"] + "-") for f in stored["files"]),
           ", ".join(f["file_name"] for f in stored["files"]))
    ist = (datetime.strptime(rec["submitted_at"], "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=5, minutes=30))
    record("every form section is stored in its own field",
           stored["addr"] == [PII_ADDRESS, "", "Example City", "Haryana", "122001"]
           and stored["quals"] == [["class_x", "Class X", 2006, ""],
                                   ["class_xii", "Class XII / Diploma", 2008, "Physics, Chemistry,\nMathematics"]]
           and stored["exp"] == [["Example School", "2015-06", "2020-05", 0, 60]]
           and stored["months"] == 60 and stored["fresher"] == 0
           and stored["ctc"][:2] == [0.0, 6.5] and not stored["ctc"][2] and stored["consent"] == 1
           and stored["job"] == JOB and stored["category"] == "academic"
           and stored["form_version"] == rec["form_version"] and stored["decl"] == ["decl-2026-12-v1", 1],
           json.dumps({k: stored[k] for k in ("addr", "exp", "ctc")}))
    record("form submission time is kept (converted to IST) and the receipt time is separate",
           stored["submitted_at"].startswith(ist.strftime("%Y-%m-%d %H:%M:%S")) and stored["received_at"] != "None",
           f"submitted_at={stored['submitted_at']}")
    record("replies contain no applicant data", not reply_has_pii(body) and not reply_has_pii(body2))

    ts_now = int(time.time())
    for name, call in (
        ("bad signature is rejected (401)", lambda: send(raw, signature="0" * 64)),
        ("signature older than 5 minutes is rejected (401)", lambda: send(raw, timestamp=ts_now - 301)),
        ("timestamp >60 s in the future is rejected (401)", lambda: send(raw, timestamp=ts_now + 120)),
    ):
        status, _ = call()
        record(name, status == 401, f"HTTP {status}")

    ts, sig = sign(raw)
    tampered = raw.replace(PII_ADDRESS.encode(), PII_ADDRESS.replace("77", "78").encode())
    status, _ = send(tampered, timestamp=ts, signature=sig)
    record("body changed after signing is rejected (401)", status == 401, f"HTTP {status}")

    def refused(label, rec_, files_, want_status, payload=None):
        status, body = send(build(rec_, files_, payload=payload))
        record(f"{label} ({want_status})", status == want_status, f"HTTP {status}")
        record(f"  ...and created no applicant", not applicants_with_uuid(rec_["submission_uuid"]))
        if reply_has_pii(body):
            record(f"  ...and its reply has no applicant data", False)

    rec, files = submission()
    with_file(rec, files, 0, make_pdf(padding=5_000_001))
    refused("file over 5,000,000 bytes is rejected", rec, files, 413)

    rec, files = submission()
    with_file(rec, files, 0, b"<!doctype html><title>x</title>")
    refused("HTML disguised as PDF is rejected", rec, files, 415)

    for label, content in (
        ("damaged PDF (valid header, broken body)", b"%PDF-1.4\n%not really a pdf\n"),
        ("PDF with JavaScript on a page", make_pdf(javascript="page")),
        ("PDF with JavaScript in the document open action", make_pdf(javascript="document")),
        ("PDF with JavaScript in a separate catalog object", make_pdf(javascript="indirect")),
    ):
        rec, files = submission(ip="203.0.113.12")
        with_file(rec, files, 0, content)
        refused(f"{label} is rejected", rec, files, 415)

    rec, files = submission()
    with_file(rec, files, 1, fake_png(1)[:40])
    refused("truncated photo is rejected", rec, files, 415)

    rec, files = submission()
    rec["aadhaar"] = "000000000000"
    refused("unknown payload field (e.g. aadhaar) is rejected", rec, files, 400)

    rec, files = submission()
    rec["schema"] = "sqf-outbox-v2"
    refused("an unknown outbox schema is rejected", rec, files, 400)

    rec, files = submission(job="no-such-post")
    refused("unknown Job Opening is refused as unprocessable", rec, files, 422)

    rec, files = submission()
    files.pop()
    rec["files"].pop()
    refused("an application without a signature is rejected", rec, files, 400)

    rec, files = submission()
    refused("a file listed in the payload but not sent is rejected", rec, files[:-1], 400)

    rec, files = submission()
    entry, content = files[0]
    files[0] = (entry, content + b"\n%tampered")
    refused("a file whose bytes differ from the payload's SHA-256 is rejected", rec, files, 400)

    rec, files = submission()
    stray = file_entry("doc_degree", make_pdf(fill=b"stray"), "application/pdf")
    refused("an extra uploaded part not in the payload is rejected", rec,
            files + [(stray, make_pdf(fill=b"stray"))], 400)

    first, files = submission()
    status, _ = send(build(first, files))
    clash = dict(first, reference=first["reference"][:-1] + ("A" if first["reference"][-1] != "A" else "B"))
    status, body = send(build(clash, files))
    record("same submission UUID with a different reference is a conflict (409)", status == 409, f"HTTP {status}")

    status, _ = send(b"", method="GET")
    record("GET is not accepted", status in (403, 405), f"HTTP {status}")


def test_closed_job_opening():
    print("\n## Closed Job Opening")
    site("frappe.db.set_value('Job Opening', P['j'], 'status', 'Closed')", j=JOB)
    try:
        rec, files = submission(ip="203.0.113.13")
        status, _ = send(build(rec, files))
    finally:
        site("frappe.db.set_value('Job Opening', P['j'], 'status', 'Open')", j=JOB)
    record("an application for a closed opening is refused as unprocessable (422), not a server error",
           status == 422, f"HTTP {status}")
    status, body = send(build(rec, files))
    record("after HR reopens the opening, the same request is accepted (manual resend works)",
           status == 200 and (body.get("message") or {}).get("status") == "created", f"HTTP {status}")


TEST_ACCOUNTS = (f"fake.staff.{RUN}@example.test", f"fake.hr.{RUN}@example.test")


def test_file_permission_hook():
    print("\n## Risk 1: File permission hook")
    # The check needs two back-office ("System User") accounts. Remove them
    # afterwards, whatever happens: only Administrator may stay in the back
    # office (hardening review 2026-12-07), also when this runs on staging.
    try:
        _file_permission_checks()
    finally:
        left = site(
            """
for user in P['users']:
    if frappe.db.exists('User', user):
        frappe.delete_doc('User', user, ignore_permissions=True, force=True)
result = [u for u in P['users'] if frappe.db.exists('User', u)]
""",
            users=list(TEST_ACCOUNTS),
        )
        record("the test's two back-office accounts are deleted afterwards", left == [], f"left={left}")


def _file_permission_checks():
    rec, files = submission(ip="203.0.113.21")
    status, body = send(build(rec, files))
    if status != 200:
        record("setup: create an applicant with a private CV", False, f"HTTP {status}")
        return
    cv_bytes = files[0][1]
    staff_password = secrets.token_urlsafe(24)
    hr_password = secrets.token_urlsafe(24)
    info = site(
        """
name = P['ref']
f = frappe.get_all('File', filters={'attached_to_name': name, 'attached_to_field': 'resume_attachment'},
                   fields=['name', 'file_url'])[0]
from frappe.utils.password import update_password
for user, role, pw in ((P['staff'], 'Employee', P['pw']), (P['hr'], 'HR User', P['hrpw'])):
    if not frappe.db.exists('User', user):
        u = frappe.new_doc('User'); u.email = user; u.first_name = 'Fake ' + role
        u.send_welcome_email = 0; u.append('roles', {'role': role}); u.insert(ignore_permissions=True)
    update_password(user, pw)
doc = frappe.get_doc('File', f['name'])
result = {
  'file': f, 'user_type': frappe.db.get_value('User', P['staff'], 'user_type'),
  'staff_can_read_applicant': frappe.has_permission('Job Applicant', 'read', doc=name, user=P['staff']),
  'staff': {p: frappe.has_permission('File', p, doc=doc, user=P['staff']) for p in ('read', 'write', 'delete')},
  'hr': {p: frappe.has_permission('File', p, doc=doc, user=P['hr']) for p in ('read', 'write')},
}
""",
        ref=rec["reference"], staff=TEST_ACCOUNTS[0], pw=staff_password,
        hr=TEST_ACCOUNTS[1], hrpw=hr_password,
    )
    record("setup: staff user is a Desk user without Job Applicant access",
           info["user_type"] == "System User" and not info["staff_can_read_applicant"])
    for ptype in ("read", "write", "delete"):
        record(f"staff without HR access cannot {ptype} an applicant's private file",
               not info["staff"][ptype], f"has_permission={info['staff'][ptype]}")
    record("an HR User can read and edit the applicant's files (control)",
           info["hr"]["read"] and info["hr"]["write"], f"{info['hr']}")

    def login(user, password):
        # Password, then the emailed code (checkpoint 7, see signin.py).
        from signin import sign_in  # noqa: PLC0415

        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

        def post(data):
            req = urllib.request.Request(BASE + "/api/method/login", data=urllib.parse.urlencode(data).encode())
            try:
                with opener.open(req, timeout=30) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as err:
                return err.code, err.read()
        status, _reply = sign_in(post, user, password)
        return opener if status == 200 else None

    opener = login(TEST_ACCOUNTS[0], staff_password)
    hr_opener = login(TEST_ACCOUNTS[1], hr_password)
    record("setup: staff and HR users can sign in", bool(opener and hr_opener))
    if not (opener and hr_opener):
        return

    def get(op, path):
        try:
            with op.open(BASE + path, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, b""

    status, content = get(opener, info["file"]["file_url"])
    record("staff without HR access cannot download the private CV over HTTP",
           status in (401, 403, 404) and content != cv_bytes, f"HTTP {status}")
    status, content = get(urllib.request.build_opener(), info["file"]["file_url"])
    record("anonymous visitor cannot download the private CV", content != cv_bytes, f"HTTP {status}")
    status, content = get(hr_opener, info["file"]["file_url"])
    record("an HR User can download the CV (control)", status == 200 and content == cv_bytes, f"HTTP {status}")

    api_path = "/api/resource/File/" + urllib.parse.quote(info["file"]["name"])
    status, _ = get(opener, api_path)
    record("staff without HR access cannot read the file record via the data API", status != 200, f"HTTP {status}")
    status, listing = get(opener, "/api/resource/File?limit_page_length=500&fields=" +
                          urllib.parse.quote('["name"]'))
    names = [row["name"] for row in json.loads(listing or b'{"data": []}').get("data", [])]
    record("staff without HR access do not see the file in File lists", info["file"]["name"] not in names,
           f"HTTP {status}")
    req = urllib.request.Request(
        BASE + api_path, data=json.dumps({"is_private": 0}).encode(), method="PUT",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with opener.open(req, timeout=30) as resp:
            status = resp.status
    except urllib.error.HTTPError as err:
        status = err.code
    record("staff without HR access cannot make the private CV public", status != 200, f"HTTP {status}")
    req = urllib.request.Request(BASE + api_path, method="DELETE", headers={"Accept": "application/json"})
    try:
        with opener.open(req, timeout=30) as resp:
            status = resp.status
    except urllib.error.HTTPError as err:
        status = err.code
    still_there = site("result = bool(frappe.db.exists('File', P['f']))", f=info["file"]["name"])
    record("staff without HR access cannot delete the applicant's CV",
           still_there, f"HTTP {status}, file record {'kept' if still_there else 'DELETED'}")


def test_race():
    print("\n## Risk 2: duplicate-submission race")
    rec, files = submission(ip="203.0.113.31")
    raw = build(rec, files)
    ts, sig = sign(raw)
    barrier = threading.Barrier(6)
    outcomes = []

    def worker():
        barrier.wait()
        outcomes.append(send(raw, timestamp=ts, signature=sig))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    statuses = sorted(s for s, _ in outcomes)
    answers = {json.dumps({k: (b.get("message") or {}).get(k) for k in ("submission_uuid", "reference")})
               for s, b in outcomes}
    kinds = sorted((b.get("message") or {}).get("status", "-") for _, b in outcomes)
    rows = applicants_with_uuid(rec["submission_uuid"])
    record("6 simultaneous identical requests create exactly one applicant", len(rows) == 1, f"{len(rows)} rows")
    record("every simultaneous request gets HTTP 200 naming the same UUID and reference",
           statuses == [200] * 6 and len(answers) == 1, f"statuses {statuses}")
    record("exactly one reply says created, the rest duplicate",
           kinds == ["created"] + ["duplicate"] * 5, f"{kinds}")


def test_rate_limit():
    print("\n## Risk 6: frappe.cache rate limit (10 per applicant IP per minute)")
    # The limit counts per calendar minute (api.py: time // 60). Start at the
    # beginning of a minute so the 11 requests cannot straddle two counts.
    into_minute = time.time() % 60
    if into_minute > 15:
        time.sleep(60 - into_minute + 0.5)
    statuses = []
    for _ in range(11):
        rec, files = submission(ip="198.51.100.77")
        statuses.append(send(build(rec, files))[0])
    record("first 10 from one applicant IP accepted, 11th refused (429)",
           statuses[:10] == [200] * 10 and statuses[10] == 429, f"statuses {statuses}")


def count_private_files():
    # Uploaded files only. Record PDFs ("-record-vN.pdf") are written by the
    # background job for other applications while this test runs.
    return site("import glob\nresult = len([f for f in glob.glob(frappe.get_site_path('private', 'files', '*'))"
                " if '-record-v' not in f])")


def set_system_setting(field, value):
    """Change one System Settings value for the running dashboard; returns the old value.

    Saving and then clearing the cache once was flaky (2026-12-04 run): a web
    worker that read the settings just before the save can write the old copy
    back into the shared cache after it was cleared. So keep clearing until the
    cache has shown the new value (or nothing) twice in a row.
    """
    return site(
        "import time\n"
        "prev = frappe.db.get_single_value('System Settings', P['field'])\n"
        "frappe.db.set_single_value('System Settings', P['field'], P['value'])\n"
        "frappe.db.commit()\n"
        "key = frappe.get_document_cache_key('System Settings', 'System Settings')\n"
        "good = 0\n"
        "for _ in range(40):\n"
        "    frappe.local.cache.clear()\n"
        "    cached = frappe.cache.get_value(key)\n"
        "    if cached is None or cached.get(P['field']) == P['value']:\n"
        "        good += 1\n"
        "        if good == 2:\n"
        "            break\n"
        "    else:\n"
        "        good = 0\n"
        "        frappe.clear_document_cache('System Settings', 'System Settings')\n"
        "        frappe.db.commit()\n"
        "    time.sleep(0.25)\n"
        "else:\n"
        "    raise RuntimeError('System Settings cache did not pick up the change')\n"
        "result = prev",
        field=field, value=value)


def test_rollback_on_file_failure():
    print("\n## Risk 6: no half-saved applications or orphan files")
    # (a) A file over Frappe's own size setting is refused before anything is written.
    before = set_system_setting("max_file_size", 1)
    files_before = count_private_files()
    try:
        rec, files = submission(ip="203.0.113.41")
        with_file(rec, files, 0, make_pdf(padding=1_500_000, fill=RUN[:1].encode()))
        status, _ = send(build(rec, files))
    finally:
        set_system_setting("max_file_size", before or 0)
    record("a file over the site's size setting is refused (413) before anything is saved",
           status == 413, f"HTTP {status}")
    record("  ...no applicant and no file left behind",
           not applicants_with_uuid(rec["submission_uuid"]) and count_private_files() == files_before)

    # (b) A failure AFTER the applicant and CV were written: the site allows
    # only PDF uploads, so Frappe refuses the photo (second file).
    prev = set_system_setting("allowed_file_extensions", "PDF")
    files_before = count_private_files()
    try:
        rec, files = submission(ip="203.0.113.42")
        status, body = send(build(rec, files))
    finally:
        set_system_setting("allowed_file_extensions", prev or "")
    record("a failure after the CV is written is a server error (5xx, so the sender retries)",
           500 <= status < 600, f"HTTP {status}")
    record("  ...no applicant row is left behind", not applicants_with_uuid(rec["submission_uuid"]))
    files_after = count_private_files()
    record("  ...and no orphan file is left on disk", files_after == files_before,
           f"{files_before} -> {files_after} files")
    status, body = send(build(rec, files))
    record("  ...and the same request succeeds once the setting is fixed",
           status == 200 and (body.get("message") or {}).get("status") == "created", f"HTTP {status}")


def test_size_limits():
    print("\n## Risk 6: request-size limits")
    # CV + 7 more files of 4.99 MB = 39.9 MB, plus the small photo and signature.
    big = [(slot, make_pdf(4_990_000, fill), "application/pdf", "uploaded") for slot, fill in (
        ("doc_degree", b"b"), ("doc_degree", b"c"), ("doc_experience", b"d"), ("doc_experience", b"e"),
        ("doc_marksheet", b"f"), ("doc_marksheet", b"g"), ("doc_bedctet", b"h"))]
    rec, files = submission(ip="203.0.113.51", extra_files=big)
    with_file(rec, files, 0, make_pdf(4_990_000, b"a"))
    total = sum(len(c) for _, c in files)
    status, _ = send(build(rec, files))
    record("an application with 40 MB of files is accepted (form maximum)", status == 200,
           f"HTTP {status}, {total:,} bytes")
    more = big + [(slot, make_pdf(4_999_000, fill), "application/pdf", "uploaded") for slot, fill in (
        ("doc_bedctet", b"i"), ("doc_photo", b"j"))]
    rec, files = submission(ip="203.0.113.52", extra_files=more)
    with_file(rec, files, 0, make_pdf(4_999_000, b"a"))
    status, _ = send(build(rec, files))
    record("a body over 45 MiB is refused (413)", status == 413,
           f"HTTP {status}, {sum(len(c) for _, c in files):,} bytes")


def test_no_pii_in_logs():
    print("\n## Risk 4: applicant data in logs")
    # Force a server-side (5xx) error with applicant data in the request;
    # test_rollback_on_file_failure already caused an internal error (500).
    rec, files = submission(ip="203.0.113.61")
    site("frappe.db.set_value('User', P['u'], 'enabled', 0)", u=ENV["RECRUITMENT_INGEST_USER"])
    try:
        status, body = send(build(rec, files))
    finally:
        site("frappe.db.set_value('User', P['u'], 'enabled', 1)", u=ENV["RECRUITMENT_INGEST_USER"])
    record("misconfigured ingest user fails closed (503)", status == 503, f"HTTP {status}")
    record("the 503 reply contains no applicant data", not reply_has_pii(body))
    time.sleep(3)
    markers = [PII_NAME, PII_MOBILE, PII_ADDRESS, "@example.test"]
    error_logs = site(
        "rows = frappe.get_all('Error Log', fields=['method', 'error'], order_by='creation desc', limit=200)\n"
        "result = {'count': len(rows), 'ingest': sum(1 for r in rows if 'ingest' in (r.method or '') + (r.error or '')),"
        " 'hits': [m for m in P['m'] for r in rows if m in (r.method or '') or m in (r.error or '')]}",
        m=markers,
    )
    record("Error Log entries contain no applicant data",
           not error_logs["hits"],
           f"{error_logs['count']} entries ({error_logs['ingest']} about ingest), hits={sorted(set(error_logs['hits']))}")
    logs = subprocess.run(["docker", "compose", "logs", "--no-color"], cwd=STACK,
                          capture_output=True, check=False).stdout.decode("utf-8", "replace")
    files_text = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "bash", "-c", "cat logs/*.log 2>/dev/null"],
        cwd=STACK, capture_output=True, check=False,
    ).stdout.decode("utf-8", "replace")
    hits = sorted({m for m in markers[:3] if m in logs or m in files_text})
    record("container and Frappe log files contain no applicant data", not hits, f"hits={hits}")


def test_secrets_storage():
    print("\n## Risk 5: where secrets live")
    dump = subprocess.run(
        ["docker", "compose", "exec", "-T", "-e", "MYSQL_PWD=" + ENV["DB_ROOT_PASSWORD"], "db",
         "mariadb-dump", "-uroot", "--all-databases", "--skip-comments"],
        cwd=STACK, capture_output=True, check=False,
    ).stdout
    record("database dump taken", len(dump) > 100_000, f"{len(dump) // 1024} KiB")
    record("ingest HMAC secret is not stored in the database", SECRET not in dump)
    conf = site("result = sorted(frappe.get_site_config().keys())")
    print(f"      site_config.json keys: {conf}")


def test_shared_email_examples():
    """wp-plugin/tests/tricky_inputs.json (review 2026-12-04): every address the
    form accepts must pass Frappe's own check, and every address the form
    refuses must fail it, so nothing is lost between the two."""
    cases = json.loads((ROOT / "wp-plugin/tests/tricky_inputs.json").read_text(encoding="utf-8"))
    # The form lower-cases the domain before sending.
    sent = [e.split("@")[0] + "@" + e.split("@")[1].lower() for e in cases["emails_accepted"]]
    verdicts = site(
        "result = [bool(frappe.utils.validate_email_address(e)) for e in P['accepted']]"
        " + [bool(frappe.utils.validate_email_address(e)) for e in P['refused']]",
        accepted=sent, refused=cases["emails_refused"],
    )
    accepted, refused = verdicts[:len(sent)], verdicts[len(sent):]
    record("shared list: every email the form accepts is accepted by the dashboard",
           all(accepted), str([e for e, ok in zip(sent, accepted) if not ok]))
    record("shared list: every email the form refuses is also refused by the dashboard",
           not any(refused), str([e for e, ok in zip(cases["emails_refused"], refused) if ok]))


def main():
    for test in (test_contract, test_shared_email_examples, test_closed_job_opening, test_file_permission_hook, test_race,
                 test_rate_limit, test_rollback_on_file_failure, test_size_limits,
                 test_no_pii_in_logs, test_secrets_storage):
        try:
            test()
        except Exception as exc:  # report and continue with the next group
            record(f"{test.__name__} ran to completion", False, repr(exc)[:300])
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
