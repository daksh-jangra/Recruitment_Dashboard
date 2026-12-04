#!/usr/bin/env python3
"""Documents, virus scan and application record tests (phase 3, checkpoint 4)
on the LOCAL stack.

Creates one fake applicant (docs.test@example.test) with:
  - a clean PDF CV, also used for the degree slot (stored once, shared);
  - a JPEG photo carrying fake camera and location details (EXIF);
  - a PNG signature carrying a hidden text comment;
  - a "mark sheet" containing the EICAR test string (a harmless file every
    virus scanner reports as infected).
It then queues the background job exactly as the website's ingest does and
waits for the real worker and ClamAV to finish.

Then checks, through the server and not the screen:
  - the EICAR file is held (quarantined, moved out of the files folder,
    recorded) and nobody can open it;
  - photo and signature metadata are removed; PDFs are unchanged;
  - HR Admin and HR Manager can open and download clean documents, with
    reference-based names and protective headers, and every view and
    download is recorded; the Auditor, the Interviewer, a user with no HR
    role and signed-out visitors cannot;
  - the application record v1 exists, its SHA-256 matches, its personal
    details are masked; HR Admin, Manager and Auditor can open it;
  - only HR Admin can create a new version, and v1 never changes; a record
    whose file no longer matches its fingerprint is refused;
  - files waiting for the scan are refused; the per-person limit works;
  - Frappe's own /private/files address is closed to HR accounts.

The test applicant is left in place (fake) so the screens can show it, and is
recreated on each run. Needs the stack running and setup-site.sh completed.
Usage (from the project root):  python3 local-frappe/tests/test_hiring_documents.py
Exit code 0 = every test passed.
"""

import hashlib
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_hiring_access import ACCOUNTS, API, NO_ROLE, PASSWORD, Browser, record, results, site  # noqa: E402
from test_hiring_applications import get_json, post, signed_in  # noqa: E402

ADMIN, MANAGER, INTERVIEWER, AUDITOR = "Hiring Admin", "Hiring Manager", "Hiring Interviewer", "Hiring Auditor"
EMAIL = "docs.test@example.test"

# Built from pieces so this source file itself is not flagged by a scanner.
EICAR = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


SETUP = r"""
import io, os
from datetime import datetime
from PIL import Image, PngImagePlugin
from frappe.utils.pdf import get_pdf
from recruitment_dashboard.hiring import documents

def remove(email):
    for name in frappe.get_all('Job Applicant', filters={'email_id': email}, pluck='name'):
        for row in frappe.get_all('Hiring Document', filters={'applicant': name}, fields=['name', 'file_url', 'status']):
            frappe.db.delete('Hiring Document', row.name)
        for doctype in ('Application Record', 'Hiring Event', 'Hiring Note'):
            frappe.db.delete(doctype, {'applicant': name})
        frappe.delete_doc('Job Applicant', name, force=True, ignore_permissions=True)
    held = documents.quarantine_dir()
    for f in os.listdir(held) if os.path.isdir(held) else []:
        if f.startswith(P['eicar_sha']):
            os.remove(os.path.join(held, f))
    frappe.db.commit()

remove(P['email'])
ref = 'SQF-' + datetime.now().strftime('%y%m%d') + '-DT0001'
# Interviews left on this reference (for example fake screenshot data) would
# make the interview taker one of its panel and so allowed to open its CV.
for iv in frappe.get_all('Interview', filters={'job_applicant': ref}, pluck='name'):
    for fb in frappe.get_all('Interview Feedback', filters={'interview': iv}, pluck='name'):
        frappe.db.delete('Skill Assessment', {'parent': fb})
        frappe.db.delete('Interview Feedback', fb)
    frappe.db.delete('Interview Detail', {'parent': iv})
    frappe.db.delete('Interview', iv)
frappe.db.commit()
base = frappe.get_doc('Job Applicant', {'email_id': 'seed.03@example.test'})
doc = frappe.copy_doc(base)
doc.email_id = P['email']
doc.reference_number = ref
doc.applicant_name = 'Docs Testperson (fake)'
doc.hr_stage = 'Under review'
doc.submission_uuid = '00000000-0000-4000-8000-0000000d0c01'  # fake, unique
doc.insert(set_name=ref, ignore_permissions=True)

def jpeg_with_exif():
    img = Image.new('RGB', (64, 48), (180, 40, 40))
    exif = Image.Exif()
    exif[0x010F] = 'FakeCamTestMake'      # Make
    exif[0x013B] = 'FakeArtistTest'       # Artist
    gps = exif.get_ifd(0x8825)
    gps[1] = 'N'; gps[2] = (28.0, 27.0, 0.0)  # fake latitude
    out = io.BytesIO(); img.save(out, 'JPEG', exif=exif); return out.getvalue()

def png_with_text():
    img = Image.new('RGB', (120, 40), (255, 255, 255))
    info = PngImagePlugin.PngInfo(); info.add_text('Comment', 'fake-secret-meta')
    out = io.BytesIO(); img.save(out, 'PNG', pnginfo=info); return out.getvalue()

cv = get_pdf('<h1>Fake CV</h1><p>Docs Testperson (fake)</p>')
files = {
    'resume_attachment': ('pdf', cv),
    'doc_degree_1': ('pdf', cv),                     # same content: stored once
    'applicant_photo': ('jpg', jpeg_with_exif()),
    'declaration_signature': ('png', png_with_text()),
    'doc_marksheet_1': ('pdf', P['eicar'].encode()),
}
values = {}
for field, (ext, content) in files.items():
    # Frappe itself refuses a "PDF" that is not a valid PDF (it checks with
    # pypdf on upload), so the EICAR file is stored as a placeholder PDF and
    # its bytes are swapped on disk below, as an infected file would arrive.
    stored = get_pdf('<p>placeholder mark sheet (fake)</p>') if field == 'doc_marksheet_1' else content
    f = frappe.get_doc({'doctype': 'File', 'file_name': f'{ref}-{field}.{ext}', 'content': stored,
                        'is_private': 1, 'attached_to_doctype': 'Job Applicant',
                        'attached_to_name': ref, 'attached_to_field': field}).insert(ignore_permissions=True)
    values[field] = f.file_url
    # Frappe may itself strip image metadata on upload (a system setting);
    # put the original bytes back so this tests our own clean-up.
    with open(documents.private_path(f.file_url), 'wb') as fh:
        fh.write(content)
frappe.db.set_value('Job Applicant', ref, values, update_modified=False)
frappe.db.commit()
# Exactly what the ingest endpoint does after saving the files.
documents.queue_applicant(ref)
frappe.db.commit()
result = {'reference': ref, 'urls': values, 'cv_sha': hashlib.sha256(cv).hexdigest()}
""".replace("hashlib.sha256", "__import__('hashlib').sha256")

STATE = r"""
import hashlib, io, os
from recruitment_dashboard.hiring import documents
ref = P['reference']
rows = {r.field: r for r in frappe.get_all('Hiring Document', filters={'applicant': ref},
        fields=['field', 'file_url', 'status', 'finding', 'metadata_removed', 'engine'])}
recs = frappe.get_all('Application Record', filters={'applicant': ref},
                      fields=['version', 'sha256', 'file_url', 'template_version', 'created_by'], order_by='version')
out = {'rows': {k: dict(v) for k, v in rows.items()}, 'records': [dict(r) for r in recs]}
def disk(url):
    try:
        return open(documents.private_path(url), 'rb').read()
    except OSError:
        return None
out['disk_sha'] = {}
for field, url in P.get('urls', {}).items():
    data = disk(url)
    out['disk_sha'][field] = hashlib.sha256(data).hexdigest() if data is not None else None
for r in recs:
    data = disk(r.file_url)
    out.setdefault('record_disk_sha', {})[r.version] = hashlib.sha256(data).hexdigest() if data else None
events = frappe.get_all('Hiring Event', filters={'applicant': ref}, fields=['event', 'detail', 'user'], order_by='creation')
out['events'] = [dict(e) for e in events]
held = documents.quarantine_dir()
out['held_files'] = sorted(f for f in os.listdir(held) if f.startswith(P.get('eicar_sha', '-'))) if os.path.isdir(held) else []
photo = disk(P['urls']['applicant_photo']) if P.get('urls') else None
if photo:
    from PIL import Image
    im = Image.open(io.BytesIO(photo))
    out['photo_exif_tags'] = len(im.getexif())
    out['photo_has_make'] = b'FakeCamTestMake' in photo
    out['photo_has_gps'] = 0x8825 in im.getexif()
sig = disk(P['urls']['declaration_signature']) if P.get('urls') else None
if sig:
    out['signature_has_text'] = b'fake-secret-meta' in sig
if recs:
    from pypdf import PdfReader
    text = ''.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(disk(recs[0].file_url))).pages)
    a = frappe.db.get_value('Job Applicant', ref, ['phone_number', 'father_husband_name', 'address_line1', 'pin_code', 'reference_number', 'current_ctc_lpa', 'expected_ctc_lpa'], as_dict=True)
    out['record_text'] = {
        'has_reference': ref in text,
        'has_phone': (a.phone_number or 'x').replace(' ', '')[-6:] in text.replace(' ', ''),
        'has_father': (a.father_husband_name or 'x') in text,
        'has_address': (a.address_line1 or 'x') in text,
        'has_pin': (a.pin_code or 'x') in text,
        'has_masked_mobile': '•••' in text or '•' in text,
        'has_salary_word': 'CTC' in text or 'LPA' in text,
    }
result = out
"""


def wait_for_scan(info):
    """Wait for the background worker (queue "long") to finish this applicant."""
    params = dict(info, eicar_sha=hashlib.sha256(EICAR.encode()).hexdigest())
    for _ in range(60):
        state = site(STATE, **params)
        pending = [k for k, r in state["rows"].items() if r["status"] == "Pending"]
        if state["rows"] and not pending and state["records"]:
            return state
        time.sleep(2)
    return state


def doc_url(ref, slot, download=False):
    q = {"reference": ref, "slot": slot}
    if download:
        q["download"] = "1"
    return API + "open_document?" + urllib.parse.urlencode(q)


def record_url(ref, version, download=False):
    q = {"reference": ref, "version": str(version)}
    if download:
        q["download"] = "1"
    return API + "open_record?" + urllib.parse.urlencode(q)


def check_headers(label, headers):
    csp = headers.get("Content-Security-Policy", "")
    record(f"{label}: nosniff header", headers.get("X-Content-Type-Options") == "nosniff")
    record(f"{label}: not cached (no-store)", "no-store" in (headers.get("Cache-Control") or ""))
    record(f"{label}: only our pages may frame it", "frame-ancestors 'self'" in csp and headers.get("X-Frame-Options") == "SAMEORIGIN", csp)
    record(f"{label}: nothing inside may load or run (default-src 'none')", "default-src 'none'" in csp)


# --- tests --------------------------------------------------------------------

def test_scan(state, info):
    print("\n## Background scan, quarantine and metadata")
    rows = state["rows"]
    record("every slot has a scan row", set(rows) == set(info["urls"]), str(sorted(rows)))
    for field in ("resume_attachment", "doc_degree_1", "applicant_photo", "declaration_signature"):
        record(f"{field}: clean", rows.get(field, {}).get("status") == "Clean", str(rows.get(field)))
    held = rows.get("doc_marksheet_1", {})
    record("EICAR file: held by the virus scan", held.get("status") == "Quarantined", str(held))
    record("EICAR file: ClamAV's finding recorded", "eicar" in (held.get("finding") or "").lower(), held.get("finding"))
    record("scan engine and database version recorded", (rows.get("resume_attachment", {}).get("engine") or "").startswith("ClamAV "))
    record("EICAR file: moved out of the files folder", state["disk_sha"].get("doc_marksheet_1") is None)
    record("EICAR file: kept in the quarantine folder", len(state["held_files"]) == 1, str(state["held_files"]))
    record("EICAR file: 'Document held by virus scan' recorded",
           any(e["event"] == "Document held by virus scan" and e["detail"] == "Mark sheets" for e in state["events"]))
    record("CV and degree share one stored file", info["urls"]["resume_attachment"] == info["urls"]["doc_degree_1"])
    record("PDF left unchanged by the clean-up", state["disk_sha"].get("resume_attachment") == info["cv_sha"])
    record("photo: camera details removed", state.get("photo_has_make") is False and state.get("photo_exif_tags") == 0,
           f"tags={state.get('photo_exif_tags')}")
    record("photo: location removed", state.get("photo_has_gps") is False)
    record("photo marked 'metadata removed'", rows.get("applicant_photo", {}).get("metadata_removed") == 1)
    record("signature: hidden text removed", state.get("signature_has_text") is False)


def test_record(state):
    print("\n## Application record PDF")
    recs = state["records"]
    record("record v1 created after the scan", len(recs) == 1 and recs[0]["version"] == 1, str(len(recs)))
    if not recs:
        return
    v1 = recs[0]
    record("template version stored", v1["template_version"] == "record-v1")
    record("created by the system", v1["created_by"] == "Administrator")
    record("SHA-256 matches the stored file", state["record_disk_sha"].get("1") == v1["sha256"])
    record("stored privately", v1["file_url"].startswith("/private/files/"))
    t = state["record_text"]
    record("record shows the reference", t["has_reference"])
    record("record has no mobile number", not t["has_phone"])
    record("record has no father's/husband's name", not t["has_father"])
    record("record has no address or PIN code", not t["has_address"] and not t["has_pin"])
    record("record shows masked values", t["has_masked_mobile"])
    record("record has no salary", not t["has_salary_word"])
    record("'Application record created' recorded",
           any(e["event"] == "Application record created" and e["detail"] == "version 1" for e in state["events"]))


def test_open(ref, info, state):
    print("\n## Opening documents (HR Admin, HR Manager)")
    for role in (ADMIN, MANAGER):
        b = signed_in(role)
        name = role.replace("Hiring ", "HR ")
        status, data, _ = get_json(b, "get_documents", {"reference": ref})
        slots = {d["slot"]: d for d in (data or {}).get("documents") or []}
        record(f"{name}: document list", status == 200 and "cv" in slots, str(status))
        record(f"{name}: held file listed as held, cannot open",
               slots.get("marksheet-1", {}).get("status") == "Quarantined" and not slots.get("marksheet-1", {}).get("can_open"))
        record(f"{name}: no file paths or original names in the list", "/private/" not in str(data) and "file_url" not in str(data))
        record(f"{name}: can_regenerate only for HR Admin", (data or {}).get("can_regenerate") is (role == ADMIN))

        status, headers, body = b.request(doc_url(ref, "cv"), accept="*/*")
        record(f"{name}: open CV -> 200", status == 200, str(status))
        record(f"{name}: CV sent as PDF", (headers.get("Content-Type") or "").startswith("application/pdf"), headers.get("Content-Type"))
        disp = headers.get("Content-Disposition") or ""
        record(f"{name}: shown in the page, named by reference", disp.startswith("inline") and f"{ref}-cv.pdf" in disp, disp)
        record(f"{name}: CV content is the stored file", hashlib.sha256(body).hexdigest() == info["cv_sha"])
        check_headers(f"{name} CV", headers)

        status, headers, body = b.request(doc_url(ref, "cv", download=True), accept="*/*")
        disp = headers.get("Content-Disposition") or ""
        record(f"{name}: download -> attachment named by reference", status == 200 and disp.startswith("attachment") and f"{ref}-cv.pdf" in disp, disp)

        status, headers, body = b.request(doc_url(ref, "photo"), accept="*/*")
        record(f"{name}: photo sent as JPEG without camera details",
               status == 200 and headers.get("Content-Type", "").startswith("image/jpeg") and b"FakeCamTestMake" not in body,
               headers.get("Content-Type"))
        status, headers, body = b.request(doc_url(ref, "signature"), accept="*/*")
        record(f"{name}: signature opens (PNG)", status == 200 and headers.get("Content-Type", "").startswith("image/png"))

        status, _h, _b = b.request(doc_url(ref, "marksheet-1"), accept="*/*")
        record(f"{name}: held (infected) file refused", status == 403, str(status))
        status, _h, _b = b.request(doc_url(ref, "experience-1"), accept="*/*")
        record(f"{name}: empty slot -> not found", status == 404, str(status))
        status, _h, _b = b.request(doc_url(ref, "../../site_config"), accept="*/*")
        record(f"{name}: made-up slot -> not found", status == 404, str(status))
        status, _h, _b = b.request(doc_url("SQF-000000-ZZZZZZ", "cv"), accept="*/*")
        record(f"{name}: unknown reference -> not found", status == 404, str(status))
        status, _h, _b = b.request(info["urls"]["resume_attachment"], accept="*/*")
        record(f"{name}: Frappe's /private/files address closed", status in (403, 404), str(status))

    after = site(STATE, **dict(info, eicar_sha=""))
    by = {(e["event"], e["detail"], e["user"]) for e in after["events"]}
    for role in (ADMIN, MANAGER):
        user = ACCOUNTS[role]
        record(f"{role.replace('Hiring ', 'HR ')}: CV view recorded", ("Document opened", "CV / résumé", user) in by)
        record(f"{role.replace('Hiring ', 'HR ')}: CV download recorded", ("Document downloaded", "CV / résumé", user) in by)
    refused = [e for e in after["events"] if e["detail"] == "Mark sheets" and e["event"] != "Document held by virus scan"]
    record("refused attempts open nothing and record no view", not refused)


def test_records_http(ref, info):
    print("\n## Application record access")
    for role in (ADMIN, MANAGER, AUDITOR):
        name = role.replace("Hiring ", "HR ") if role != AUDITOR else "Auditor"
        b = signed_in(role)
        status, headers, body = b.request(record_url(ref, 1), accept="*/*")
        state = site(STATE, **dict(info, eicar_sha=""))
        sha = state["records"][0]["sha256"] if state["records"] else ""
        record(f"{name}: record v1 opens as PDF", status == 200 and headers.get("Content-Type", "").startswith("application/pdf"), str(status))
        record(f"{name}: record matches its SHA-256", hashlib.sha256(body).hexdigest() == sha)
        record(f"{name}: record named by reference", f"{ref}-record-v1.pdf" in (headers.get("Content-Disposition") or ""))
        check_headers(f"{name} record", headers)
        record(f"{name}: record view recorded",
               any(e["event"] == "Application record opened" and e["user"] == ACCOUNTS[role] for e in state["events"]))
        for bad in ("abc", "0", "99", "1 or 1=1"):
            status, _h, _b = b.request(record_url(ref, bad), accept="*/*")
            record(f"{name}: record version {bad!r} -> not found", status == 404, str(status))

    print("\n## Auditor: masked record only")
    b = signed_in(AUDITOR)
    status, data, _ = get_json(b, "get_documents", {"reference": ref})
    record("Auditor: viewer data has no documents", status == 200 and data.get("documents") is None, str(status))
    record("Auditor: viewer data has the records", status == 200 and len(data.get("records") or []) >= 1)
    for slot in ("cv", "photo", "signature", "marksheet-1"):
        status, _h, _b = b.request(doc_url(ref, slot), accept="*/*")
        record(f"Auditor: document {slot} refused", status == 403, str(status))
    status, data, _ = get_json(b, "get_applicant", {"reference": ref})
    docs = (data or {}).get("documents") or []
    record("Auditor: applicant page lists documents but none can be opened", docs and not any(d["can_open"] for d in docs))
    record("Auditor: applicant page lists the record", len((data or {}).get("records") or []) >= 1)
    record("Auditor: signature not openable", not (data or {}).get("declaration", {}).get("signature_can_open"))


def test_regenerate(ref, info):
    print("\n## New record version (HR Admin only)")
    method = "regenerate_record"
    for role in (MANAGER, AUDITOR):
        status, _ = post(signed_in(role), method, {"reference": ref})
        record(f"{role.replace('Hiring ', '')}: new version refused", status == 403, str(status))
    admin = signed_in(ADMIN)
    status, _ = post(admin, method, {"reference": ref}, csrf="0" * 56)
    record("HR Admin: wrong anti-forgery token refused", status == 400, str(status))
    status, _h, _b = admin.request(API + method + "?reference=" + ref)
    record("HR Admin: GET cannot create a version", status != 200, str(status))
    before = site(STATE, **dict(info, eicar_sha=""))
    status, data = post(admin, method, {"reference": ref})
    record("HR Admin: new version created", status == 200 and (data or {}).get("version") == 2, f"{status} {data}")
    after = site(STATE, **dict(info, eicar_sha=""))
    v1b = before["records"][0]
    v1a = after["records"][0]
    record("v1 row unchanged", v1a == v1b)
    record("v1 file unchanged", after["record_disk_sha"].get("1") == v1b["sha256"])
    record("v2 stored separately with its own SHA-256",
           len(after["records"]) == 2 and after["records"][1]["file_url"] != v1a["file_url"]
           and after["record_disk_sha"].get("2") == after["records"][1]["sha256"])
    record("v2 created by HR Admin", len(after["records"]) == 2 and after["records"][1]["created_by"] == ACCOUNTS[ADMIN])
    record("'version 2' recorded", any(e["event"] == "Application record created" and e["detail"] == "version 2"
                                       and e["user"] == ACCOUNTS[ADMIN] for e in after["events"]))

    # A record whose file was changed on disk must never be served.
    site("""
from recruitment_dashboard.hiring import documents
url = frappe.db.get_value('Application Record', {'applicant': P['ref'], 'version': 2}, 'file_url')
with open(documents.private_path(url), 'ab') as fh:
    fh.write(b'%tampered')
result = True
""", ref=ref)
    status, _h, _b = admin.request(record_url(ref, 2), accept="*/*")
    record("record changed on disk -> refused", status == 417, str(status))
    status, _h, _b = admin.request(record_url(ref, 1), accept="*/*")
    record("v1 still opens", status == 200, str(status))

    # Review 2026-12-04: two "new version" clicks at the same moment must get
    # two different version numbers (the applicant is locked while one is made).
    import threading
    answers = []
    def press():
        answers.append(post(admin, method, {"reference": ref}))
    threads = [threading.Thread(target=press) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    versions = site("result = sorted(frappe.get_all('Application Record', filters={'applicant': P['ref']}, pluck='version'))", ref=ref)
    record("two new versions at the same moment: both made, numbers 3 and 4, no number twice",
           [a[0] for a in answers] == [200, 200] and versions == [1, 2, 3, 4], f"{[a[0] for a in answers]} {versions}")


def test_pending_and_limit(ref, info):
    print("\n## Waiting files and the per-person limit")
    site("frappe.db.set_value('Hiring Document', {'applicant': P['ref'], 'field': 'resume_attachment'}, 'status', 'Pending')\nfrappe.db.commit()\nresult = True", ref=ref)
    b = signed_in(ADMIN)
    status, _h, _b = b.request(doc_url(ref, "cv"), accept="*/*")
    record("file waiting for the scan refused", status == 403, str(status))
    status, data, _ = get_json(b, "get_documents", {"reference": ref})
    cv = [d for d in (data or {}).get("documents") or [] if d["slot"] == "cv"]
    record("listed as 'Pending', cannot open", cv and cv[0]["status"] == "Pending" and not cv[0]["can_open"])
    status, _ = post(b, "regenerate_record", {"reference": ref})
    record("new record version refused while a scan is waiting", status == 417, str(status))
    site("frappe.db.set_value('Hiring Document', {'applicant': P['ref'], 'field': 'resume_attachment'}, 'status', 'Clean')\nfrappe.db.commit()\nresult = True", ref=ref)

    user = ACCOUNTS[MANAGER]
    key_code = "key = frappe.cache.make_key('hiring:docs:' + P['user'])\n"
    site(key_code + "frappe.cache.set(key, 100, ex=600)\nresult = True", user=user)
    m = signed_in(MANAGER)
    status, _h, _b = m.request(doc_url(ref, "cv"), accept="*/*")
    record("101st document in 10 minutes refused (429)", status == 429, str(status))
    status, _h, _b = m.request(record_url(ref, 1), accept="*/*")
    record("limit covers records too", status == 429, str(status))
    site(key_code + "frappe.cache.delete(key)\nresult = True", user=user)
    status, _h, _b = m.request(doc_url(ref, "cv"), accept="*/*")
    record("opens again once the window has passed", status == 200, str(status))


def test_refused(ref):
    print("\n## Interviewer, no HR role, signed out")
    methods = [doc_url(ref, "cv"), record_url(ref, 1),
               API + "get_documents?reference=" + ref]
    visitors = {"Interviewer": signed_in(INTERVIEWER), "No HR role": Browser(), "Signed out": Browser()}
    visitors["No HR role"].login(NO_ROLE, PASSWORD)
    for label, b in visitors.items():
        for url in methods:
            status, _h, body = b.request(url, accept="*/*")
            short = url.split("/")[-1].split("?")[0].split(".")[-1]
            record(f"{label}: {short} refused", status in (401, 403) and not body.startswith(b"%PDF"), str(status))
        status, _ = post(b, "regenerate_record", {"reference": ref})
        record(f"{label}: regenerate refused", status in (400, 401, 403), str(status))
    page = f"/hiring/applications/{ref}/documents"
    for role, want in ((ADMIN, 200), (MANAGER, 200), (AUDITOR, 200), (INTERVIEWER, 403)):
        status, _h, _b = signed_in(role).page(page)
        record(f"{role.replace('Hiring ', '')}: viewer page -> {want}", status == want, str(status))
    status, headers, _b = Browser().page(page)
    record("signed out: viewer page -> sign-in", status in (301, 302) and "/login" in (headers.get("Location") or ""), str(status))


def main():
    if len(PASSWORD) < 16:
        print("HIRING_TEST_PASSWORD missing in local-frappe/.env: run init-env.sh and setup-site.sh")
        return 1
    eicar_sha = hashlib.sha256(EICAR.encode()).hexdigest()
    info = site(SETUP, email=EMAIL, eicar=EICAR, eicar_sha=eicar_sha)
    ref = info["reference"]
    print(f"Fake applicant {ref}: waiting for the background scan…")
    state = wait_for_scan(info)
    for test in (lambda: test_scan(state, info), lambda: test_record(state), lambda: test_open(ref, info, state),
                 lambda: test_records_http(ref, info), lambda: test_regenerate(ref, info),
                 lambda: test_pending_and_limit(ref, info), lambda: test_refused(ref)):
        try:
            test()
        except Exception as exc:  # report and continue
            record("test group ran to completion", False, repr(exc)[:300])
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
