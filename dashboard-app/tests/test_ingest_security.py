"""Offline tests for the ingest checks (no Frappe needed).

Run: python3 -m unittest discover -s dashboard-app/tests -v
PDF and image tests need pypdf and Pillow (both ship with Frappe); they are
skipped if missing on this computer and always run inside the container.
"""

import copy
import hashlib
import hmac
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dashboard-app"))
sys.path.insert(0, str(ROOT / "ops"))

from build_ingest_example import fake_png, fake_submission, file_entry, make_pdf  # noqa: E402
from recruitment_dashboard.ingest_security import (  # noqa: E402
    AuthenticationError,
    ConflictError,
    PayloadError,
    UnsupportedFileError,
    UploadTooLargeError,
    check_same_submission,
    create_or_get_submission,
    detect_type,
    format_months,
    inspect_image,
    inspect_pdf,
    match_uploads,
    parse_payload,
    validate_payload,
    verify_signature,
)
from recruitment_dashboard.permissions import (  # noqa: E402
    ingest_file_permission,
    ingest_file_query_conditions,
)

try:
    import pypdf  # noqa: F401
    import PIL  # noqa: F401

    HAVE_READERS = True
except ImportError:
    HAVE_READERS = False

FAKE_SECRET = b"fake-local-test-secret-with-at-least-32-bytes"
NOW = datetime(2026, 12, 2, 6, 0, 0, tzinfo=timezone.utc)  # 11:30 IST


def signature_for(body, timestamp, secret=FAKE_SECRET):
    message = str(timestamp).encode("ascii") + b"." + body
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def fresh():
    record, files = fake_submission(now=NOW, seed=7)
    return record, files


class SignatureTests(unittest.TestCase):
    def test_valid_signature_is_accepted(self):
        body, ts = b"fake multipart body", "1800000000"
        self.assertTrue(verify_signature(body, ts, signature_for(body, ts), FAKE_SECRET, now=1_800_000_000))

    def test_bad_signature_is_rejected(self):
        with self.assertRaises(AuthenticationError):
            verify_signature(b"body", "1800000000", "0" * 64, FAKE_SECRET, now=1_800_000_000)

    def test_stale_signed_request_is_rejected_as_replay(self):
        body, ts = b"body", "1799999699"
        with self.assertRaises(AuthenticationError):
            verify_signature(body, ts, signature_for(body, ts), FAKE_SECRET, now=1_800_000_000)

    def test_future_timestamp_beyond_skew_is_rejected(self):
        body, ts = b"body", "1800000061"
        with self.assertRaises(AuthenticationError):
            verify_signature(body, ts, signature_for(body, ts), FAKE_SECRET, now=1_800_000_000)


class PayloadTests(unittest.TestCase):
    def assertRejected(self, record, code=None):
        with self.assertRaises(PayloadError) as caught:
            validate_payload(record, now=NOW)
        if code:
            self.assertEqual(str(caught.exception), code)

    def test_plugin_record_is_accepted_and_normalised(self):
        record, _files = fresh()
        result = validate_payload(record, now=NOW)
        self.assertEqual(result["reference"], record["reference"])
        self.assertEqual(result["submitted_at"], NOW)
        self.assertEqual(result["employment"]["expected_ctc_lpa"], 6.5)
        self.assertIsNone(result["employment"]["notice_period"])
        self.assertEqual([f["position"] for f in result["files"]], [1, 1, 1])

    def test_exact_plugin_json_bytes_parse(self):
        record, _files = fresh()
        text = json.dumps(record, indent=4, ensure_ascii=False) + "\n"
        self.assertEqual(parse_payload(text, now=NOW)["submission_uuid"], record["submission_uuid"])

    def test_unknown_or_missing_keys_are_rejected(self):
        for mutate in (
            lambda r: r.update(aadhaar="not-real"),
            lambda r: r["address"].update(country="India"),
            lambda r: r["qualifications"][0].update(extra="x"),
            lambda r: r["files"][0].update(path="/etc/passwd"),
            lambda r: r.pop("talent_pool_consent"),
            lambda r: r["employment"].update(bonus=1),
        ):
            record, _ = fresh()
            mutate(record)
            with self.subTest(record=mutate):
                self.assertRejected(record)

    def test_duplicate_json_keys_and_nan_are_rejected(self):
        record, _ = fresh()
        text = json.dumps(record)
        with self.assertRaises(PayloadError):
            parse_payload(text[:-1] + ', "email": "other@example.invalid"}', now=NOW)
        with self.assertRaises(PayloadError):
            parse_payload(text.replace('"expected_ctc_lpa": 6.5', '"expected_ctc_lpa": NaN'), now=NOW)

    def test_wrong_schema_is_refused(self):
        record, _ = fresh()
        record["schema"] = "sqf-outbox-v2"
        self.assertRejected(record, "unsupported:schema")

    def test_email_up_to_140_characters(self):
        record, _ = fresh()
        record["email"] = "a" * 64 + "@" + "b" * 71 + ".test"
        self.assertEqual(len(record["email"]), 141)
        self.assertRejected(record, "invalid:email")
        record["email"] = record["email"][1:]
        validate_payload(record, now=NOW)

    def test_unsafe_text_is_rejected(self):
        for field, value in (
            ("full_name", "Fake 2 Candidate"),
            ("full_name", "Fake  Candidate"),
            ("father_husband_name", "<b>Parent</b>"),
        ):
            record, _ = fresh()
            record[field] = value
            with self.subTest(field=field, value=value):
                self.assertRejected(record)
        record, _ = fresh()
        record["address"]["line1"] = "Road\x07"
        self.assertRejected(record, "invalid:address.line1")
        record, _ = fresh()
        record["qualifications"][1]["subjects"] = "Physics\nChemistry"
        validate_payload(record, now=NOW)  # line breaks allowed in subjects

    def test_names_in_other_scripts_are_accepted(self):
        record, _ = fresh()
        record["full_name"] = record["declaration"]["typed_name"] = "अनीता शर्मा"
        validate_payload(record, now=NOW)

    def test_reference_must_carry_the_ist_submission_date(self):
        record, _ = fresh()
        record["reference"] = "SQF-261201" + record["reference"][10:]
        self.assertRejected(record, "invalid:reference")
        record["reference"] = "SQF-261202-ILOU00"  # I, L, O, U are not Crockford
        self.assertRejected(record, "invalid:reference")

    def test_future_submission_time_is_rejected(self):
        record, _ = fresh()
        record["submitted_at"] = (NOW + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertRejected(record, "invalid:submitted_at")

    def test_declaration_must_be_accepted_by_the_same_name(self):
        record, _ = fresh()
        record["declaration"]["accepted"] = False
        self.assertRejected(record, "invalid:declaration.accepted")
        record, _ = fresh()
        record["declaration"]["typed_name"] = "Someone Else"
        self.assertRejected(record, "invalid:declaration.typed_name")

    def test_experience_totals_must_add_up(self):
        record, _ = fresh()
        record["total_experience_months"] = 61
        self.assertRejected(record, "invalid:total_experience_months")
        record, _ = fresh()
        record["experience"][0]["total"] = "60 months"
        self.assertRejected(record, "invalid:experience.0.total")
        record, _ = fresh()
        record["fresher"] = True
        self.assertRejected(record, "invalid:experience")

    def test_current_job_counts_to_the_submission_month(self):
        record, _ = fresh()
        row = record["experience"][0]
        row.update({"from": "2025-12", "to": None, "current": True, "total_months": 13, "total": "1 year 1 month"})
        record["total_experience_months"] = 13
        validate_payload(record, now=NOW)
        second = dict(row)
        record["experience"].append(second)
        record["total_experience_months"] = 26
        self.assertRejected(record, "invalid:experience")

    def test_qualification_rules(self):
        record, _ = fresh()
        record["qualifications"].pop()
        self.assertRejected(record, "invalid:qualifications")
        record, _ = fresh()
        record["qualifications"][0]["qualification"] = "Class 10"
        self.assertRejected(record, "invalid:qualifications.0.qualification")
        record, _ = fresh()
        record["qualifications"].append(copy.deepcopy(record["qualifications"][0]))
        self.assertRejected(record, "invalid:qualifications.2.level")

    def test_employment_values(self):
        for employment in (
            [],
            {"other": 1},
            {"expected_ctc_lpa": True},
            {"expected_ctc_lpa": 6.555},
            {"expected_ctc_lpa": 1000.01},
            {"expected_ctc_lpa": 6, "notice_period": "1 week"},
        ):
            record, _ = fresh()
            record["employment"] = employment
            with self.subTest(employment=employment):
                self.assertRejected(record)
        record, _ = fresh()
        record["employment"] = {"current_ctc_lpa": 4, "expected_ctc_lpa": 6.0, "notice_period": "30 days"}
        self.assertEqual(validate_payload(record, now=NOW)["employment"]["current_ctc_lpa"], 4.0)

    def test_form_of_2026_12_09_is_accepted(self):
        # Expected CTC, "Post held" and the father's / husband's name being
        # required all went on 2026-12-09; files from the earlier form still import.
        record, _ = fake_submission(now=NOW, seed=9, proofs=True)
        record["form_version"] = "form-spec-2026-12-09"
        record["employment"] = {}
        record["father_husband_name"] = ""
        for row in record["experience"]:
            row["post_held"] = ""
        result = validate_payload(record, now=NOW)
        self.assertEqual(result["employment"], {"current_ctc_lpa": None, "expected_ctc_lpa": None, "notice_period": None})
        self.assertEqual(result["father_husband_name"], "")
        self.assertTrue(all(row["post_held"] == "" for row in result["experience"]))
        record["employment"] = {"current_ctc_lpa": 4.5, "notice_period": "30 days"}
        self.assertEqual(validate_payload(record, now=NOW)["employment"]["expected_ctc_lpa"], None)
        record["father_husband_name"] = " "
        self.assertRejected(record, "invalid:father_husband_name")

    def test_format_months_matches_the_plugin(self):
        self.assertEqual(format_months(1), "1 month")
        self.assertEqual(format_months(12), "1 year")
        self.assertEqual(format_months(25), "2 years 1 month")


def _signature(record):
    return next(f for f in record["files"] if f["slot"] == "signature")


class ManifestAndUploadTests(unittest.TestCase):
    def test_drawn_signature_has_no_file_name_like_the_plugin(self):
        # The plugin stores a signature drawn on the form with original_name
        # null (class-sqf-uploads.php); found in checkpoint 4 end-to-end.
        record, _ = fresh()
        self.assertEqual(_signature(record)["source"], "drawn")
        self.assertIsNone(_signature(record)["original_name"])
        validate_payload(record, now=NOW)

    def test_file_list_rules(self):
        cases = {
            "unknown slot": lambda r: r["files"][0].update(slot="doc_aadhaar"),
            "missing cv": lambda r: r["files"].pop(0),
            "drawn document": lambda r: r["files"][0].update(source="drawn"),
            "pdf named png": lambda r: r["files"][0].update(stored_name="0" * 32 + ".png"),
            "photo as pdf": lambda r: r["files"][1].update(mime="application/pdf"),
            "same stored name": lambda r: r["files"][1].update(stored_name=r["files"][2]["stored_name"]),
            "uploaded file without a name": lambda r: r["files"][0].update(original_name=None),
            "uploaded file with an empty name": lambda r: r["files"][0].update(original_name=""),
            "drawn signature with a name": lambda r: _signature(r).update(original_name="sig.png"),
        }
        for label, mutate in cases.items():
            record, _ = fresh()
            mutate(record)
            with self.subTest(label), self.assertRaises(PayloadError):
                validate_payload(record, now=NOW)
        record, _ = fresh()
        record["files"].append(dict(record["files"][1], stored_name="1" * 32 + ".png"))
        with self.assertRaises(PayloadError):
            validate_payload(record, now=NOW)  # two photos

    def test_size_limits_return_413(self):
        record, _ = fresh()
        record["files"][0]["size"] = 5_000_001
        with self.assertRaises(UploadTooLargeError):
            validate_payload(record, now=NOW)
        record, _ = fresh()
        record["files"][0]["size"] = 5_000_000
        for slot in ("doc_marksheet", "doc_degree", "doc_bedctet", "doc_experience"):
            for _n in range(2):
                entry = file_entry(slot, b"x", "application/pdf")
                entry["size"] = 5_000_000
                record["files"].append(entry)
        with self.assertRaises(UploadTooLargeError):
            validate_payload(record, now=NOW)  # over 40,000,000 in total

    def test_current_form_needs_one_proof_per_row(self):
        record, _ = fake_submission(now=NOW, seed=8, proofs=True)
        slots = [e["slot"] for e in validate_payload(record, now=NOW)["files"]]
        self.assertEqual(
            sorted(s for s in slots if s.startswith("proof_")),
            ["proof_class_x", "proof_class_xii", "proof_experience_1"],
        )

        def without(slot):
            changed = copy.deepcopy(record)
            changed["files"] = [e for e in changed["files"] if e["slot"] != slot]
            return changed

        for slot in ("proof_class_x", "proof_class_xii", "proof_experience_1"):
            with self.subTest(missing=slot), self.assertRaises(PayloadError):
                validate_payload(without(slot), now=NOW)

        extra = {
            "proof for a job not sent": file_entry("proof_experience_2", b"%PDF", "application/pdf"),
            "proof for an additional row not sent": file_entry("proof_additional_1", b"%PDF", "application/pdf"),
            "proof for a qualification not sent": file_entry("proof_graduation", b"%PDF", "application/pdf"),
            "old mark sheet slot": file_entry("doc_marksheet", b"%PDF", "application/pdf"),
            "two proofs for one job": file_entry("proof_experience_1", b"%PDF", "application/pdf"),
        }
        for label, entry in extra.items():
            changed = copy.deepcopy(record)
            changed["files"].append(entry)
            with self.subTest(extra=label), self.assertRaises(PayloadError):
                validate_payload(changed, now=NOW)

        # A fresher sends no job, so no job proof.
        fresher = without("proof_experience_1")
        fresher["fresher"], fresher["experience"], fresher["total_experience_months"] = True, [], 0
        self.assertTrue(validate_payload(fresher, now=NOW)["fresher"])

        # Additional qualifications are numbered in the order they are sent.
        two = copy.deepcopy(record)
        for n in (1, 2):
            two["qualifications"].append({
                "qualification": f"Diploma {n}", "board_institute_university": "Example Institute",
                "passing_year": 2010, "percentage_grade": "70%", "subjects": "", "level": "additional"})
            two["files"].append(file_entry(f"proof_additional_{n}", b"%PDF", "application/pdf"))
        self.assertEqual(len(validate_payload(two, now=NOW)["files"]), len(record["files"]) + 2)

    def test_earlier_form_sends_no_proofs(self):
        record, _ = fresh()
        self.assertEqual(record["form_version"], "form-spec-2026-12-01")
        validate_payload(record, now=NOW)  # still accepted, without proofs
        record["files"].append(file_entry("proof_class_x", b"%PDF", "application/pdf"))
        with self.assertRaises(PayloadError):
            validate_payload(record, now=NOW)

    def test_uploads_must_match_the_list_exactly(self):
        record, files = fresh()
        manifest = validate_payload(record, now=NOW)["files"]
        parts = [(e["slot"], e["stored_name"], c) for e, c in files]
        self.assertEqual(len(match_uploads(manifest, parts)), 3)
        bad = {
            "missing": parts[:-1],
            "extra": parts + [("doc_degree", "a" * 32 + ".pdf", b"%PDF")],
            "repeated": parts + [parts[0]],
            "wrong field": [("documents",) + parts[0][1:]] + parts[1:],
            "changed bytes": [parts[0][:2] + (parts[0][2] + b" ",)] + parts[1:],
        }
        for label, uploads in bad.items():
            with self.subTest(label), self.assertRaises(PayloadError):
                match_uploads(manifest, uploads)

    def test_detected_type_must_match(self):
        entry = {"slot": "doc_cv", "mime": "application/pdf"}
        detect_type(b"x", entry, lambda _c, mime=False: "application/pdf")
        with self.assertRaises(UnsupportedFileError):
            detect_type(b"x", entry, lambda _c, mime=False: "text/html")


@unittest.skipUnless(HAVE_READERS, "pypdf and Pillow not installed on this computer")
class ContentInspectionTests(unittest.TestCase):
    def test_plain_pdf_is_accepted(self):
        inspect_pdf(make_pdf(), "doc_cv")

    def test_damaged_pdf_is_refused_with_415(self):
        for content in (b"%PDF-1.4\n%%EOF\n", make_pdf()[:60], b"%PDF-1.4\n" + os.urandom(2000)):
            with self.subTest(size=len(content)), self.assertRaises(UnsupportedFileError):
                inspect_pdf(content, "doc_cv")

    def test_javascript_anywhere_is_refused(self):
        for place in ("page", "document", "indirect"):
            with self.subTest(place=place), self.assertRaises(UnsupportedFileError):
                inspect_pdf(make_pdf(javascript=place), "doc_cv")

    def test_javascript_hidden_in_a_compressed_object_stream_is_refused(self):
        from io import BytesIO

        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject, NameObject, TextStringObject

        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        action = DictionaryObject(
            {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert(1)")}
        )
        writer._root_object[NameObject("/OpenAction")] = writer._add_object(action)
        writer.compress_identical_objects()
        out = BytesIO()
        writer.write(out)
        with self.assertRaises(UnsupportedFileError):
            inspect_pdf(out.getvalue(), "doc_cv")

    def test_encrypted_pdf_is_refused(self):
        from io import BytesIO

        from pypdf import PdfWriter

        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        writer.encrypt("fake-password", algorithm="AES-128")
        out = BytesIO()
        writer.write(out)
        with self.assertRaises(UnsupportedFileError):
            inspect_pdf(out.getvalue(), "doc_cv")

    def test_images_must_decode_as_their_type(self):
        inspect_image(fake_png(3), "image/png", "doc_photo")
        with self.assertRaises(UnsupportedFileError):
            inspect_image(fake_png(3), "image/jpeg", "doc_photo")
        with self.assertRaises(UnsupportedFileError):
            inspect_image(fake_png(3)[:40], "image/png", "doc_photo")


class IdempotencyTests(unittest.TestCase):
    def test_existing_submission_is_returned_without_creating(self):
        calls = []
        result, created = create_or_get_submission(
            lambda: {"submission_uuid": "u", "reference": "r"},
            lambda: calls.append("create"),
            (KeyError,),
            lambda: calls.append("rollback"),
        )
        self.assertFalse(created)
        self.assertEqual(calls, [])
        self.assertEqual(result["reference"], "r")

    def test_lost_race_rolls_back_and_returns_the_winner(self):
        lookups, calls = [], []

        def lookup():
            lookups.append(1)
            return {"submission_uuid": "u", "reference": "r"} if len(lookups) > 1 else None

        def create():
            raise KeyError("duplicate")

        result, created = create_or_get_submission(lookup, create, (KeyError,), lambda: calls.append("rollback"))
        self.assertFalse(created)
        self.assertEqual(calls, ["rollback"])

    def test_unique_clash_without_a_winner_is_a_conflict(self):
        def create():
            raise KeyError("duplicate")

        with self.assertRaises(ConflictError):
            create_or_get_submission(lambda: None, create, (KeyError,), lambda: None)

    def test_same_uuid_with_another_reference_is_a_conflict(self):
        payload = {"submission_uuid": "u", "reference": "SQF-261202-AAAAAA"}
        check_same_submission(dict(payload), payload)
        with self.assertRaises(ConflictError):
            check_same_submission({"submission_uuid": "u", "reference": "SQF-261202-BBBBBB"}, payload)


class FilePermissionHookTests(unittest.TestCase):
    ENV = {"RECRUITMENT_INGEST_USER": "ingest@example.invalid"}

    def test_hook_does_not_decide_for_other_users(self):
        # None lets Frappe's own File check decide (private file -> rights
        # on the attached Job Applicant). True here exposed every CV (cp2).
        with patch.dict(os.environ, self.ENV):
            for ptype in ("read", "write", "delete", "share", "create"):
                with self.subTest(ptype=ptype):
                    self.assertIsNone(ingest_file_permission({}, ptype=ptype, user="hr@example.invalid"))

    def test_ingest_user_can_only_create(self):
        frappe_stub = SimpleNamespace(flags={})  # outside the ingest save step
        with patch.dict(os.environ, self.ENV), patch.dict(sys.modules, {"frappe": frappe_stub}):
            self.assertTrue(ingest_file_permission({}, ptype="create", user="ingest@example.invalid"))
            for ptype in ("read", "write", "delete", "share", "export"):
                with self.subTest(ptype=ptype):
                    self.assertFalse(ingest_file_permission({}, ptype=ptype, user="ingest@example.invalid"))

    def test_ingest_user_reads_only_during_its_own_save(self):
        frappe_stub = SimpleNamespace(flags={"recruitment_ingest_saving_file": True})
        with patch.dict(os.environ, self.ENV), patch.dict(sys.modules, {"frappe": frappe_stub}):
            self.assertTrue(ingest_file_permission({}, ptype="read", user="ingest@example.invalid"))

    def test_unconfigured_hook_decides_nothing(self):
        with patch.dict(os.environ, {"RECRUITMENT_INGEST_USER": ""}):
            self.assertIsNone(ingest_file_permission({}, ptype="read", user="anyone@example.invalid"))

    def test_query_hides_files_from_the_ingest_user_only(self):
        with patch.dict(os.environ, self.ENV):
            self.assertEqual(ingest_file_query_conditions(user="ingest@example.invalid"), "1=0")
            self.assertEqual(ingest_file_query_conditions(user="hr@example.invalid"), "")


if __name__ == "__main__":
    unittest.main()
