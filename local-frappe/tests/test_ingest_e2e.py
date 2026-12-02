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
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
STACK = HERE.parent
ROOT = STACK.parent
sys.path.insert(0, str(ROOT / "ops"))
from build_ingest_example import BOUNDARY, fake_png, multipart_part  # noqa: E402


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


def make_pdf(padding=0, fill=b"0", javascript=None):
    """A small but valid one-page PDF; `padding` bytes make it larger.
    javascript: None, "page" (page open action) or "document" (document
    open action, the usual place attackers put it)."""
    action = b"<</S/JavaScript/JS(app.alert(1))>>"
    catalog = b"<</Type/Catalog/Pages 2 0 R"
    page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]"
    if javascript == "document":
        catalog += b"/OpenAction" + action
    elif javascript == "page":
        page += b"/AA<</O" + action + b">>"
    objects = [
        catalog + b">>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        page + b">>",
    ]
    out = b"%PDF-1.4\n"
    if padding:
        out += b"%" + fill * padding + b"\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj".encode() + body + b"endobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


FAKE_PDF = make_pdf()
# Distinctive fake values, searched for in logs afterwards.
PII_NAME = f"Zqxfake Testperson{RUN}"
PII_MOBILE = "+919000012345"
PII_ADDRESS = f"77 Zqxfake Lane {RUN}"

results = []


def record(name, passed, detail=""):
    results.append((name, passed))
    print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""), flush=True)


# --- request helpers -----------------------------------------------------------

def payload(submission_uuid, email, ip="203.0.113.10", **overrides):
    body = {
        "submission_uuid": submission_uuid,
        "candidate": {
            "name": PII_NAME,
            "date_of_birth": "1990-01-01",
            "father_husband_name": "Fake Parent",
            "mobile": PII_MOBILE,
            "email": email,
            "address": PII_ADDRESS,
        },
        "qualifications": [
            {
                "qualification": "Class X",
                "board_institute_university": "Example Board",
                "passing_year": 2006,
                "percentage_grade": "80%",
                "subjects": "English, Mathematics",
            }
        ],
        "experiences": [],
        "declaration": {
            "text": "I declare that the information provided is true.",
            "text_version": "v1",
            "accepted": True,
            "typed_name": PII_NAME,
        },
        "source_job_opening": JOB,
        "submitted_ip": ip,
    }
    body.update(overrides)
    return body


def build(data, documents=(), signature=True):
    raw = multipart_part(
        "payload", json.dumps(data, separators=(",", ":")).encode(), content_type="application/json"
    )
    if signature:
        raw += multipart_part("signature", fake_png(), filename="sig.png", content_type="image/png")
    for name, content, ctype in documents:
        raw += multipart_part("documents", content, filename=name, content_type=ctype)
    return raw + b"--" + BOUNDARY.encode() + b"--\r\n"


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
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        body = err.read()
        try:
            return err.code, json.loads(body or b"{}")
        except ValueError:
            return err.code, {"raw": body[:200].decode("utf-8", "replace")}


def new_ids():
    return str(uuid.uuid4()), f"fake.{secrets.token_hex(4)}@example.test"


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

def test_contract():
    print("\n## Ingest contract (docs/ingest_api.md curl cases)")
    sub, email = new_ids()
    raw = build(payload(sub, email), documents=[("cv.pdf", FAKE_PDF, "application/pdf")])
    status, body = send(raw)
    msg = body.get("message") or {}
    record("valid signed multipart request is accepted (HMAC over raw body works)",
           status == 200 and bool(msg.get("application_id")), f"HTTP {status}")
    status2, body2 = send(raw)  # exact replay
    record("replaying the same request returns the same application",
           status2 == 200 and body2.get("message") == msg, f"HTTP {status2}")
    rows = applicants_with_uuid(sub)
    record("only one applicant exists for that submission", len(rows) == 1, f"{len(rows)} rows")

    stored = site(
        """
name = frappe.db.get_value('Job Applicant', {'submission_uuid': P['u']}, 'name')
doc = frappe.get_doc('Job Applicant', name)
files = frappe.get_all('File', filters={'attached_to_doctype': 'Job Applicant', 'attached_to_name': name},
                       fields=['file_url', 'is_private', 'file_name'])
result = {'name': name, 'ref': doc.reference_number, 'sig': doc.declaration_signature,
          'files': files, 'email': doc.email_id}
""",
        u=sub,
    )
    record("both uploads stored as private files attached to the applicant",
           len(stored["files"]) == 2 and all(f["is_private"] and f["file_url"].startswith("/private/files/")
                                              for f in stored["files"]),
           f"{len(stored['files'])} files")
    record("stored file names are random, not the applicant's file names",
           not any(f["file_name"] in ("cv.pdf", "sig.png") for f in stored["files"]))
    record("signature image linked on the applicant", bool(stored["sig"]))
    record("reference number does not reveal the applicant's email",
           email not in (stored["ref"] or "") and email not in (msg.get("reference_number") or ""),
           f"reference is {'the email address' if stored['ref'] == email else stored['ref']}")
    record("application id (record name) does not reveal the applicant's email",
           email not in (stored["name"] or ""),
           "record name is the email address" if stored["name"] == email else stored["name"])

    ts_now = int(time.time())
    cases = [
        ("bad signature is rejected (401)", lambda: send(raw, signature="0" * 64), 401),
        ("signature older than 5 minutes is rejected (401)", lambda: send(raw, timestamp=ts_now - 301), 401),
        ("timestamp >60 s in the future is rejected (401)", lambda: send(raw, timestamp=ts_now + 120), 401),
    ]
    for name, call, want in cases:
        status, _ = call()
        record(name, status == want, f"HTTP {status}")

    ts, sig = sign(raw)
    tampered = raw.replace(PII_ADDRESS.encode(), PII_ADDRESS.replace("77", "78").encode())
    status, _ = send(tampered, timestamp=ts, signature=sig)
    record("body changed after signing is rejected (401)", status == 401, f"HTTP {status}")

    sub, email = new_ids()
    big = make_pdf(padding=5_000_001)
    status, _ = send(build(payload(sub, email), documents=[("big.pdf", big, "application/pdf")]))
    record("file over 5,000,000 bytes is rejected (413)", status == 413, f"HTTP {status}")
    record("rejected oversized request created no applicant", not applicants_with_uuid(sub))

    sub, email = new_ids()
    status, _ = send(build(payload(sub, email),
                           documents=[("fake.pdf", b"<!doctype html><title>x</title>", "application/pdf")]))
    record("HTML disguised as PDF is rejected (415)", status == 415, f"HTTP {status}")

    for label, content in (
        ("damaged PDF (valid header, broken body)", b"%PDF-1.4\n%not really a pdf\n"),
        ("PDF with JavaScript on a page", make_pdf(javascript="page")),
        ("PDF with JavaScript in the document open action", make_pdf(javascript="document")),
    ):
        sub, email = new_ids()
        status, _ = send(build(payload(sub, email, ip="203.0.113.12"),
                               documents=[("doc.pdf", content, "application/pdf")]))
        record(f"{label} is rejected as a client error (4xx, not a server error)",
               400 <= status < 500, f"HTTP {status}")
        record(f"rejected {label} left no applicant", not applicants_with_uuid(sub))

    sub, email = new_ids()
    data = payload(sub, email)
    data["candidate"]["aadhaar"] = "000000000000"
    status, _ = send(build(data))
    record("unknown payload field (e.g. aadhaar) is rejected (400)", status == 400, f"HTTP {status}")

    sub, email = new_ids()
    status, _ = send(build(payload(sub, email, source_job_opening="no-such-post")))
    record("unknown Job Opening is rejected (400)", status == 400, f"HTTP {status}")

    sub, email = new_ids()
    status, _ = send(build(payload(sub, email), signature=False))
    record("request without a signature image is rejected (400)", status == 400, f"HTTP {status}")

    status, _ = send(b"", method="GET")
    record("GET is not accepted", status in (403, 405), f"HTTP {status}")


def test_file_permission_hook():
    print("\n## Risk 1: File permission hook")
    sub, email = new_ids()
    status, body = send(build(payload(sub, email, ip="203.0.113.21"),
                              documents=[("cv.pdf", FAKE_PDF, "application/pdf")]))
    if status != 200:
        record("setup: create an applicant with a private CV", False, f"HTTP {status}")
        return
    staff_password = secrets.token_urlsafe(24)
    info = site(
        """
name = frappe.db.get_value('Job Applicant', {'submission_uuid': P['u']}, 'name')
f = frappe.get_all('File', filters={'attached_to_name': name, 'file_url': ['like', '%.pdf']},
                   fields=['name', 'file_url'])[0]
staff = P['staff']
if not frappe.db.exists('User', staff):
    u = frappe.new_doc('User'); u.email = staff; u.first_name = 'Fake staff (no HR role)'
    u.send_welcome_email = 0; u.append('roles', {'role': 'Employee'}); u.insert(ignore_permissions=True)
from frappe.utils.password import update_password
update_password(staff, P['pw'])
ingest = os.environ.get('RECRUITMENT_INGEST_USER')
doc = frappe.get_doc('File', f['name'])
result = {
  'file': f, 'user_type': frappe.db.get_value('User', staff, 'user_type'),
  'staff_can_read_applicant': frappe.has_permission('Job Applicant', 'read', doc=name, user=staff),
  'staff': {p: frappe.has_permission('File', p, doc=doc, user=staff) for p in ('read', 'write', 'delete')},
  'frappe_rule_alone': {p: bool(frappe.get_attr('frappe.core.doctype.file.file.has_permission')(doc, p, user=staff))
                        for p in ('read', 'write', 'delete')},
  'hooks': frappe.get_hooks('has_permission').get('File'),
}
""",
        u=sub, staff=f"fake.staff.{RUN}@example.test", pw=staff_password,
    )
    print(f"      File has_permission hooks, in call order: {list(reversed(info['hooks']))}")
    print(f"      Frappe's own File rule alone would answer: {info['frappe_rule_alone']}")
    record("setup: staff user is a Desk user without Job Applicant access",
           info["user_type"] == "System User" and not info["staff_can_read_applicant"])
    for ptype in ("read", "write", "delete"):
        record(f"staff without HR access cannot {ptype} an applicant's private file",
               not info["staff"][ptype], f"has_permission={info['staff'][ptype]}")

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    login = urllib.parse.urlencode({"usr": f"fake.staff.{RUN}@example.test", "pwd": staff_password}).encode()
    try:
        opener.open(urllib.request.Request(BASE + "/api/method/login", data=login), timeout=30)
        logged_in = True
    except urllib.error.HTTPError:
        logged_in = False
    record("setup: staff user can sign in", logged_in)

    def get(op, path):
        try:
            with op.open(BASE + path, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, b""

    status, content = get(opener, info["file"]["file_url"])
    record("staff without HR access cannot download the private CV over HTTP",
           status in (401, 403, 404) and content != FAKE_PDF, f"HTTP {status}")
    status, content = get(urllib.request.build_opener(), info["file"]["file_url"])
    record("anonymous visitor cannot download the private CV", content != FAKE_PDF, f"HTTP {status}")

    # Frappe's general data API goes through the has_permission hooks.
    api_path = "/api/resource/File/" + urllib.parse.quote(info["file"]["name"])
    status, content = get(opener, api_path)
    leaked = status == 200
    record("staff without HR access cannot read the file record via the data API",
           not leaked, f"HTTP {status}" + (", record shows the applicant it belongs to" if leaked else ""))
    req = urllib.request.Request(
        BASE + api_path, data=json.dumps({"is_private": 0}).encode(), method="PUT",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with opener.open(req, timeout=30) as resp:
            status, new_url = resp.status, json.loads(resp.read())["data"]["file_url"]
    except urllib.error.HTTPError as err:
        status, new_url = err.code, None
    record("staff without HR access cannot make the private CV public",
           status != 200, f"HTTP {status}" + (f", file moved to {new_url}" if new_url else ""))
    if new_url:
        status, content = get(urllib.request.build_opener(), new_url)
        record("the CV is not downloadable by anonymous visitors afterwards",
               content != FAKE_PDF, f"anonymous GET {new_url} -> HTTP {status}")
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
    sub, email = new_ids()
    raw = build(payload(sub, email, ip="203.0.113.31"))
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
    answers = {json.dumps(b.get("message"), sort_keys=True) for s, b in outcomes if s == 200}
    rows = applicants_with_uuid(sub)
    record("6 simultaneous identical requests create exactly one applicant", len(rows) == 1, f"{len(rows)} rows")
    record("every simultaneous request gets HTTP 200 with the same answer",
           statuses == [200] * 6 and len(answers) == 1, f"statuses {statuses}")


def test_rate_limit():
    print("\n## Risk 6: frappe.cache rate limit (10 per applicant IP per minute)")
    statuses = []
    for _ in range(11):
        sub, email = new_ids()
        statuses.append(send(build(payload(sub, email, ip="198.51.100.77")))[0])
    record("first 10 from one applicant IP accepted, 11th refused (429)",
           statuses[:10] == [200] * 10 and statuses[10] == 429, f"statuses {statuses}")


def test_rollback_on_file_failure():
    print("\n## Risk 6: rollback when saving a file fails after the applicant insert")
    before = site(
        "prev = frappe.db.get_single_value('System Settings', 'max_file_size')\n"
        "frappe.db.set_single_value('System Settings', 'max_file_size', 1)\n"
        "frappe.clear_cache()\n"
        "import glob\n"
        "result = {'prev': prev, 'files': len(glob.glob(frappe.get_site_path('private', 'files', '*')))}"
    )
    try:
        sub, email = new_ids()
        doc = make_pdf(padding=1_500_000, fill=RUN[:1].encode())  # API allows 5 MB; Frappe set to 1 MB
        status, _ = send(build(payload(sub, email, ip="203.0.113.41"),
                               documents=[("cv.pdf", doc, "application/pdf")]))
    finally:
        after = site(
            "frappe.db.set_single_value('System Settings', 'max_file_size', P['prev'] or 0)\n"
            "frappe.clear_cache()\n"
            "import glob\n"
            "result = {'files': len(glob.glob(frappe.get_site_path('private', 'files', '*')))}",
            prev=before["prev"],
        )
    record("request fails when a file cannot be saved", status != 200, f"HTTP {status}")
    record("no applicant row is left behind", not applicants_with_uuid(sub))
    record("no orphan file is left on disk", after["files"] == before["files"],
           f"{before['files']} -> {after['files']} files")


def test_size_limits():
    print("\n## Risk 6: request-size limits")
    sub, email = new_ids()
    docs = [(f"doc{i}.pdf", make_pdf(4_999_000, bytes([97 + i])), "application/pdf") for i in range(4)]
    status, _ = send(build(payload(sub, email, ip="203.0.113.51"), documents=docs))
    record("an application with 20 MB of files is accepted (form maximum)", status == 200, f"HTTP {status}")
    sub, email = new_ids()
    docs = [(f"doc{i}.pdf", make_pdf(4_999_000, bytes([97 + i])), "application/pdf") for i in range(6)]
    status, _ = send(build(payload(sub, email, ip="203.0.113.52"), documents=docs))
    record("a body over 25 MiB is refused (413)", status == 413, f"HTTP {status}")


def test_no_pii_in_logs():
    print("\n## Risk 4: applicant data in logs")
    # Force one server-side (5xx) error with applicant data in the request.
    sub, email = new_ids()
    site("frappe.db.set_value('User', P['u'], 'enabled', 0)", u=ENV["RECRUITMENT_INGEST_USER"])
    try:
        status, _ = send(build(payload(sub, email, ip="203.0.113.61")))
    finally:
        site("frappe.db.set_value('User', P['u'], 'enabled', 1)", u=ENV["RECRUITMENT_INGEST_USER"])
    record("misconfigured ingest user fails closed (503)", status == 503, f"HTTP {status}")
    time.sleep(2)
    markers = [PII_NAME, PII_MOBILE, PII_ADDRESS, "@example.test"]
    error_logs = site(
        "rows = frappe.get_all('Error Log', fields=['method', 'error'], order_by='creation desc', limit=200)\n"
        "result = {'count': len(rows), 'hits': [m for m in P['m'] for r in rows "
        "if m in (r.method or '') or m in (r.error or '')]}",
        m=markers,
    )
    record("Error Log entries contain no applicant data",
           not error_logs["hits"], f"{error_logs['count']} entries, hits={sorted(set(error_logs['hits']))}")
    logs = subprocess.run(["docker", "compose", "logs", "--no-color"], cwd=STACK,
                          capture_output=True, check=False).stdout.decode("utf-8", "replace")
    files = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "bash", "-c", "cat logs/*.log 2>/dev/null"],
        cwd=STACK, capture_output=True, check=False,
    ).stdout.decode("utf-8", "replace")
    hits = sorted({m for m in markers[:3] if m in logs or m in files})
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


def main():
    for test in (test_contract, test_file_permission_hook, test_race, test_rate_limit,
                 test_rollback_on_file_failure, test_size_limits, test_no_pii_in_logs,
                 test_secrets_storage):
        try:
            test()
        except Exception as exc:  # report and continue with the next group
            record(f"{test.__name__} ran to completion", False, repr(exc)[:300])
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
