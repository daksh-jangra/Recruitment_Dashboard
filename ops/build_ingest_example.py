"""Fake ingest requests in the plugin's outbox format (sqf-outbox-v1).

Shared by the dashboard unit tests, the local end-to-end tests and the curl
examples in docs/ingest_api.md. Fake data only.

  python3 ops/build_ingest_example.py --output /tmp/body.bin [--case valid]

prints the Content-Type header to use. Sign the file with
ops/sign_ingest_request.py.
"""

import argparse
import copy
import hashlib
import hmac
import json
import secrets
import struct
import time
import uuid
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

BOUNDARY = "----RecruitmentDashboardBoundary7MA4YWxk"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IST = timezone(timedelta(hours=5, minutes=30))
REFERENCE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
DECLARATION_TEXT = (
    "I declare that the information I have given in this application and the "
    "documents I have uploaded are true, complete, and correct to the best of "
    "my knowledge. (Fake test copy.)"
)


def png_chunk(kind, data):
    content = kind + data
    return (
        struct.pack(">I", len(data))
        + content
        + struct.pack(">I", zlib.crc32(content) & 0xFFFFFFFF)
    )


def fake_png(seed=0):
    """A valid 1x1 PNG; a different seed gives different bytes."""
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixel = bytes([0, seed % 256, (seed // 256) % 256, 0x80])
    return (
        PNG_SIGNATURE
        + png_chunk(b"IHDR", header)
        + png_chunk(b"IDAT", zlib.compress(pixel))
        + png_chunk(b"IEND", b"")
    )


def make_pdf(padding=0, fill=b"0", javascript=None):
    """A small but valid one-page PDF; `padding` bytes make it larger.

    javascript: None, "page" (page open action), "document" (document open
    action in the catalog) or "indirect" (catalog action held in its own
    object, which Frappe's own scan does not follow).
    """
    action = b"<</S/JavaScript/JS(app.alert(1))>>"
    catalog = b"<</Type/Catalog/Pages 2 0 R"
    page = b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]"
    extra = []
    if javascript == "document":
        catalog += b"/OpenAction" + action
    elif javascript == "page":
        page += b"/AA<</O" + action + b">>"
    elif javascript == "indirect":
        catalog += b"/OpenAction 4 0 R"
        extra.append(action)
    objects = [catalog + b">>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", page + b">>"] + extra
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


def new_reference(now=None):
    now = now or datetime.now(timezone.utc)
    suffix = "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))
    return "SQF-" + now.astimezone(IST).strftime("%y%m%d") + "-" + suffix


def file_entry(slot, content, mime, source="uploaded"):
    extension = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}[mime]
    return {
        "slot": slot,
        "stored_name": secrets.token_hex(16) + "." + extension,
        # Like the plugin: a drawn signature has no original file name.
        "original_name": None if source == "drawn" else f"fake-{slot}.{extension}",
        "size": len(content),
        "mime": mime,
        "sha256": hashlib.sha256(content).hexdigest(),
        "source": source,
    }


def fake_submission(
    job_id="tgt-math",
    name="Fake Candidate",
    email="candidate@example.invalid",
    mobile="+919876543210",
    address_line1="123 Example Road",
    ip="203.0.113.10",
    now=None,
    extra_files=(),
    seed=None,
    proofs=False,
):
    """Returns (record, files): the plugin's submission.json content and the
    file bytes, as [(manifest entry, content)].

    proofs=False: as the form of 2026-12-01 sent it (no proof uploads).
    proofs=True: as the form of 2026-12-03 sends it, with one proof under each
    qualification and job (Class X, Class XII and the one job)."""
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    seed = secrets.randbelow(60000) if seed is None else seed
    contents = [
        ("doc_cv", make_pdf(padding=1, fill=b"seed-%d" % seed), "application/pdf", "uploaded"),
        ("doc_photo", fake_png(seed), "image/png", "uploaded"),
        ("signature", fake_png(seed + 1), "image/png", "drawn"),
    ] + list(extra_files)
    if proofs:
        contents += [
            ("proof_class_x", make_pdf(padding=1, fill=b"x-%d" % seed), "application/pdf", "uploaded"),
            ("proof_class_xii", fake_png(seed + 2), "image/png", "uploaded"),
            ("proof_experience_1", make_pdf(padding=1, fill=b"job-%d" % seed), "application/pdf", "uploaded"),
        ]
    files = []
    for slot, content, mime, source in contents:
        files.append((file_entry(slot, content, mime, source), content))
    record = {
        "schema": "sqf-outbox-v1",
        "form_version": "form-spec-2026-12-03" if proofs else "form-spec-2026-12-01",
        "submission_uuid": str(uuid.uuid4()),
        "reference": new_reference(now),
        "submitted_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "job": {"id": job_id, "title": "TGT Mathematics", "category": "academic", "bed_ctet": "required"},
        "full_name": name,
        "date_of_birth": "1990-01-01",
        "father_husband_name": "Fake Parent",
        "mobile": mobile,
        "email": email,
        "address": {
            "line1": address_line1,
            "line2": "",
            "city": "Example City",
            "state": "Haryana",
            "pin": "122001",
        },
        "qualifications": [
            {
                "qualification": "Class X",
                "board_institute_university": "Example Board",
                "passing_year": 2006,
                "percentage_grade": "80%",
                "subjects": "",
                "level": "class_x",
            },
            {
                "qualification": "Class XII / Diploma",
                "board_institute_university": "Example Board",
                "passing_year": 2008,
                "percentage_grade": "8.2/10",
                "subjects": "Physics, Chemistry,\nMathematics",
                "level": "class_xii",
            },
        ],
        "fresher": False,
        "experience": [
            {
                "designation": "Teacher",
                "organisation": "Example School",
                "post_held": "TGT",
                "from": "2015-06",
                "to": "2020-05",
                "current": False,
                "total_months": 60,
                "total": "5 years",
            }
        ],
        "total_experience_months": 60,
        "employment": {"expected_ctc_lpa": 6.5},
        "declaration": {
            "version": "decl-2026-12-v1-DRAFT",
            "text": DECLARATION_TEXT,
            "accepted": True,
            "typed_name": name,
        },
        "talent_pool_consent": True,
        "submitted_ip": ip,
        "files": [entry for entry, _content in files],
    }
    return record, files


def payload_bytes(record):
    """JSON as the plugin writes it (pretty-printed, unescaped, newline)."""
    return (json.dumps(record, indent=4, ensure_ascii=False) + "\n").encode("utf-8")


def multipart_part(name, content, filename=None, content_type=None):
    disposition = f'Content-Disposition: form-data; name="{name}"'
    if filename is not None:
        disposition += f'; filename="{filename}"'
    headers = [disposition]
    if content_type:
        headers.append(f"Content-Type: {content_type}")
    return (
        b"--"
        + BOUNDARY.encode("ascii")
        + b"\r\n"
        + "\r\n".join(headers).encode("ascii")
        + b"\r\n\r\n"
        + content
        + b"\r\n"
    )


def build_body(record, files, payload=None):
    """Multipart body: the payload part, then one part per file named by
    slot, with the stored name as filename. `payload` overrides the JSON."""
    body = multipart_part(
        "payload", payload if payload is not None else payload_bytes(record),
        content_type="application/json",
    )
    for entry, content in files:
        body += multipart_part(entry["slot"], content, filename=entry["stored_name"], content_type=entry["mime"])
    return body + b"--" + BOUNDARY.encode("ascii") + b"--\r\n"


def sign(body, secret, timestamp=None):
    timestamp = str(int(time.time()) if timestamp is None else timestamp)
    signature = hmac.new(secret, timestamp.encode("ascii") + b"." + body, hashlib.sha256).hexdigest()
    return timestamp, signature


def example(case, job_id):
    record, files = fake_submission(job_id=job_id)
    if case == "oversized":
        content = make_pdf(padding=5_000_100)
        entry = copy.deepcopy(files[0][0])
        entry.update(size=len(content), sha256=hashlib.sha256(content).hexdigest())
        files[0] = (entry, content)
        record["files"][0] = entry
    elif case == "wrong-mime":
        content = b"<!doctype html><title>fake</title>"
        entry = copy.deepcopy(files[0][0])
        entry.update(size=len(content), sha256=hashlib.sha256(content).hexdigest())
        files[0] = (entry, content)
        record["files"][0] = entry
    return build_body(record, files)


def main():
    parser = argparse.ArgumentParser(description="Create a fake multipart ingest body.")
    parser.add_argument("--case", choices=("valid", "oversized", "wrong-mime"), default="valid")
    parser.add_argument("--job-opening", default="tgt-math", help="Existing local Job Opening name")
    parser.add_argument("--output", required=True, help="Output body file")
    args = parser.parse_args()

    Path(args.output).write_bytes(example(args.case, args.job_opening))
    print(f"Content-Type: multipart/form-data; boundary={BOUNDARY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
