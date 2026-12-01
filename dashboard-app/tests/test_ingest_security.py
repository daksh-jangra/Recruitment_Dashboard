import hashlib
import hmac
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recruitment_dashboard.permissions import (
    ingest_file_permission,
    ingest_file_query_conditions,
)
from recruitment_dashboard.ingest_security import (
    AuthenticationError,
    PayloadError,
    UnsupportedFileError,
    UploadTooLargeError,
    create_or_get_submission,
    parse_payload,
    validate_payload,
    validate_upload,
    verify_signature,
)


FAKE_SECRET = b"fake-local-test-secret-with-at-least-32-bytes"
FAKE_PAYLOAD = {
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
    "source_job_opening": "JOB-OPENING-EXAMPLE",
    "submitted_ip": "203.0.113.10",
}


def signature_for(body, timestamp, secret=FAKE_SECRET):
    message = str(timestamp).encode("ascii") + b"." + body
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


class DuplicateEntry(Exception):
    pass


class IngestSecurityTests(unittest.TestCase):
    def test_valid_signature_is_accepted(self):
        now = 1_800_000_000
        body = b"fake multipart body"
        timestamp = str(now)

        self.assertTrue(
            verify_signature(
                body,
                timestamp,
                signature_for(body, timestamp),
                FAKE_SECRET,
                now=now,
            )
        )

    def test_bad_signature_is_rejected(self):
        with self.assertRaises(AuthenticationError):
            verify_signature(
                b"fake multipart body",
                "1800000000",
                "0" * 64,
                FAKE_SECRET,
                now=1_800_000_000,
            )

    def test_stale_signed_request_is_rejected_as_replay(self):
        timestamp = "1799999699"
        body = b"fake multipart body"
        signature = signature_for(body, timestamp)

        with self.assertRaises(AuthenticationError):
            verify_signature(
                body,
                timestamp,
                signature,
                FAKE_SECRET,
                now=1_800_000_000,
            )

    def test_future_timestamp_beyond_skew_is_rejected(self):
        timestamp = "1800000061"
        body = b"fake multipart body"

        with self.assertRaises(AuthenticationError):
            verify_signature(
                body,
                timestamp,
                signature_for(body, timestamp),
                FAKE_SECRET,
                now=1_800_000_000,
            )

    def test_duplicate_submission_returns_existing_record(self):
        existing = {
            "application_id": "HR-APP-2026-00001",
            "reference_number": "HR-APP-2026-00001",
        }
        create_calls = []
        result, created = create_or_get_submission(
            FAKE_PAYLOAD["submission_uuid"],
            lambda _submission_uuid: existing,
            lambda: create_calls.append(True),
            DuplicateEntry,
        )

        self.assertEqual(result, existing)
        self.assertFalse(created)
        self.assertEqual(create_calls, [])

    def test_racing_duplicate_reloads_existing_record(self):
        existing = {
            "application_id": "HR-APP-2026-00002",
            "reference_number": "HR-APP-2026-00002",
        }
        lookup_calls = []

        def lookup(_submission_uuid):
            lookup_calls.append(True)
            return existing if len(lookup_calls) > 1 else None

        def create():
            raise DuplicateEntry()

        result, created = create_or_get_submission(
            FAKE_PAYLOAD["submission_uuid"],
            lookup,
            create,
            DuplicateEntry,
        )

        self.assertEqual(result, existing)
        self.assertFalse(created)

    def test_unknown_payload_fields_are_rejected(self):
        payload = dict(FAKE_PAYLOAD)
        payload["aadhaar"] = "not-real"

        with self.assertRaises(PayloadError):
            validate_payload(payload, today=date(2026, 1, 1))

    def test_valid_fake_payload_is_normalized(self):
        payload = validate_payload(FAKE_PAYLOAD, today=date(2026, 1, 1))

        self.assertEqual(payload["candidate"]["name"], "Fake Candidate")
        self.assertEqual(payload["submitted_ip"], "203.0.113.10")
        self.assertEqual(payload["source_job_opening"], "JOB-OPENING-EXAMPLE")
        self.assertEqual(
            payload["declaration"]["text"],
            "I declare that the information provided is true.",
        )

    def test_valid_json_payload_parses(self):
        payload = parse_payload(json.dumps(FAKE_PAYLOAD))

        self.assertEqual(payload["submission_uuid"], FAKE_PAYLOAD["submission_uuid"])

    def test_oversized_file_is_rejected_before_mime_detection(self):
        def detector_must_not_run(_content, mime=False):
            self.fail("MIME detection should not run for an oversized file.")

        with self.assertRaises(UploadTooLargeError):
            validate_upload(
                "fake.pdf",
                b"x" * 6,
                max_bytes=5,
                mime_detector=detector_must_not_run,
            )

    def test_file_at_five_megabyte_limit_is_accepted(self):
        result = validate_upload(
            "fake.pdf",
            b"x" * 5_000_000,
            max_bytes=5_000_000,
            mime_detector=lambda _content, mime=False: "application/pdf",
        )

        self.assertEqual(len(result["content"]), 5_000_000)

    def test_wrong_detected_mime_is_rejected(self):
        with self.assertRaises(UnsupportedFileError):
            validate_upload(
                "fake.pdf",
                b"<html>fake</html>",
                max_bytes=1024,
                mime_detector=lambda _content, mime=False: "text/html",
            )

    def test_valid_detected_pdf_requires_matching_extension(self):
        result = validate_upload(
            "fake.pdf",
            b"%PDF-1.7 fake",
            max_bytes=1024,
            mime_detector=lambda _content, mime=False: "application/pdf",
        )

        self.assertEqual(result["mime_type"], "application/pdf")
        self.assertEqual(result["extension"], ".pdf")

    def test_signature_must_be_an_image(self):
        with self.assertRaises(UnsupportedFileError):
            validate_upload(
                "fake.pdf",
                b"%PDF-1.7 fake",
                max_bytes=1024,
                is_signature=True,
                mime_detector=lambda _content, mime=False: "application/pdf",
            )

    def test_ingest_user_cannot_read_or_change_files(self):
        with patch.dict(os.environ, {"RECRUITMENT_INGEST_USER": "ingest@example.invalid"}):
            for permission in ("read", "write", "delete", "share", "export"):
                with self.subTest(permission=permission):
                    self.assertFalse(
                        ingest_file_permission(
                            {},
                            ptype=permission,
                            user="ingest@example.invalid",
                        )
                    )

    def test_file_permission_hook_does_not_change_other_users(self):
        with patch.dict(os.environ, {"RECRUITMENT_INGEST_USER": "ingest@example.invalid"}):
            self.assertTrue(
                ingest_file_permission(
                    {},
                    ptype="read",
                    user="hr-reviewer@example.invalid",
                )
            )

    def test_file_permission_hook_allows_read_only_during_internal_upload(self):
        frappe_stub = SimpleNamespace(
            flags={"recruitment_ingest_saving_file": True}
        )
        with (
            patch.dict(os.environ, {"RECRUITMENT_INGEST_USER": "ingest@example.invalid"}),
            patch.dict(sys.modules, {"frappe": frappe_stub}),
        ):
            self.assertTrue(
                ingest_file_permission(
                    {},
                    ptype="read",
                    user="ingest@example.invalid",
                )
            )

    def test_file_permission_query_hides_ingest_users_files(self):
        with patch.dict(os.environ, {"RECRUITMENT_INGEST_USER": "ingest@example.invalid"}):
            self.assertEqual(
                ingest_file_query_conditions(user="ingest@example.invalid"),
                "1=0",
            )
            self.assertEqual(
                ingest_file_query_conditions(user="hr-reviewer@example.invalid"),
                "",
            )


if __name__ == "__main__":
    unittest.main()
