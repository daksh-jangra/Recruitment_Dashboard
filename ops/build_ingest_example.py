import argparse
import json
import struct
import zlib
from pathlib import Path


BOUNDARY = "----RecruitmentDashboardBoundary7MA4YWxk"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_chunk(kind, data):
    content = kind + data
    return (
        struct.pack(">I", len(data))
        + content
        + struct.pack(">I", zlib.crc32(content) & 0xFFFFFFFF)
    )


def fake_png():
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\x00\x80\xff")
    return (
        PNG_SIGNATURE
        + png_chunk(b"IHDR", header)
        + png_chunk(b"IDAT", pixels)
        + png_chunk(b"IEND", b"")
    )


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


def build_body(case, job_opening):
    payload = {
        "submission_uuid": "b8e6867a-19c5-4483-9c29-4451c95a73f2",
        "candidate": {
            "name": "Fake Candidate",
            "date_of_birth": "1990-01-01",
            "father_husband_name": "Fake Parent",
            "mobile": "+919876543210",
            "email": "candidate@example.invalid",
            "address": "123 Example Road",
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
            "typed_name": "Fake Candidate",
        },
        "source_job_opening": job_opening,
        "submitted_ip": "203.0.113.10",
    }
    body = multipart_part(
        "payload",
        json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        content_type="application/json",
    )
    body += multipart_part(
        "signature",
        fake_png(),
        filename="fake-signature.png",
        content_type="image/png",
    )

    if case == "oversized":
        pdf_header = b"%PDF-1.7\n"
        content = pdf_header + (b"0" * (5_000_001 - len(pdf_header)))
        body += multipart_part(
            "documents",
            content,
            filename="oversized.pdf",
            content_type="application/pdf",
        )
    elif case == "wrong-mime":
        body += multipart_part(
            "documents",
            b"<!doctype html><title>fake</title>",
            filename="mismatch.pdf",
            content_type="application/pdf",
        )

    return body + b"--" + BOUNDARY.encode("ascii") + b"--\r\n"


def main():
    parser = argparse.ArgumentParser(
        description="Create an exact multipart body using fake applicant data."
    )
    parser.add_argument(
        "--case",
        choices=("valid", "oversized", "wrong-mime"),
        default="valid",
    )
    parser.add_argument(
        "--job-opening",
        default="JOB-OPENING-EXAMPLE",
        help="Existing local Job Opening name",
    )
    parser.add_argument("--output", required=True, help="Output body file")
    args = parser.parse_args()

    Path(args.output).write_bytes(build_body(args.case, args.job_opening))
    print(f"Content-Type: multipart/form-data; boundary={BOUNDARY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
