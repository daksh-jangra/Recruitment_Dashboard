import json
import sys
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = APP_ROOT / "recruitment_dashboard"


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


class ApplicantDataModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        all_fields = load_json(PACKAGE_ROOT / "fixtures" / "custom_field.json")
        cls.custom_fields = [f for f in all_fields if f["dt"] == "Job Applicant"]
        cls.interview_fields = [f for f in all_fields if f["dt"] == "Interview"]
        cls.all_custom_fields = all_fields
        cls.doctypes = {
            "Applicant Qualification": load_json(
                PACKAGE_ROOT
                / "recruitment_dashboard"
                / "doctype"
                / "applicant_qualification"
                / "applicant_qualification.json"
            ),
            "Applicant Experience": load_json(
                PACKAGE_ROOT
                / "recruitment_dashboard"
                / "doctype"
                / "applicant_experience"
                / "applicant_experience.json"
            ),
        }

    def test_every_app_doctype_has_a_controller_module(self):
        # Frappe imports <doctype>/<doctype>.py when installing a non-custom
        # DocType; without it "bench install-app" fails with ImportError.
        doctype_root = PACKAGE_ROOT / "recruitment_dashboard" / "doctype"
        for json_path in doctype_root.glob("*/*.json"):
            folder = json_path.parent
            self.assertEqual(json_path.stem, folder.name)
            controller = folder / (folder.name + ".py")
            self.assertTrue(controller.is_file(), f"missing {controller.name}")
            class_name = load_json(json_path)["name"].replace(" ", "")
            self.assertIn(f"class {class_name}(Document):", controller.read_text())

    def test_aadhaar_is_not_in_the_model(self):
        fieldnames = {field["fieldname"] for field in self.custom_fields}
        for doctype in self.doctypes.values():
            fieldnames.update(field["fieldname"] for field in doctype["fields"])

        self.assertFalse(any("aadhaar" in fieldname.lower() for fieldname in fieldnames))

    def test_submission_identifiers_are_unique(self):
        fields = {field["fieldname"]: field for field in self.custom_fields}

        self.assertEqual(fields["submission_uuid"]["unique"], 1)
        self.assertEqual(fields["reference_number"]["unique"], 1)
        self.assertEqual(fields["submission_uuid"]["read_only"], 1)
        self.assertEqual(fields["reference_number"]["read_only"], 1)

    def test_form_sections_follow_the_requested_order(self):
        fields = {field["fieldname"]: field for field in self.custom_fields}
        expected_insertions = {
            "candidate_details_section": "job_title",
            "qualifications_section": "pin_code",
            "experience_section": "qualifications",
            "employment_section": "experiences",
            "documents_section": "notice_period",
            # The proof fields (form of 2026-12-03) come after the old document fields.
            "declaration_section": "proof_experience_10",
            "submission_metadata_section": "talent_pool_consent",
        }

        for fieldname, insert_after in expected_insertions.items():
            with self.subTest(fieldname=fieldname):
                self.assertEqual(fields[fieldname]["insert_after"], insert_after)

    def test_custom_fields_form_one_unbroken_chain(self):
        # Each field is placed after the previous one, starting at the HRMS
        # field job_title, so Frappe shows them in this order.
        previous = "job_title"
        for field in self.custom_fields:
            self.assertEqual(field["insert_after"], previous, field["fieldname"])
            self.assertEqual(field["name"], "Job Applicant-" + field["fieldname"])
            self.assertEqual(field["module"], "Recruitment Dashboard")
            previous = field["fieldname"]

    def test_interview_fields_follow_to_time_and_are_read_only(self):
        # Checkpoint 5: our extra Interview fields, set only by hiring/interviews.py.
        self.assertEqual(len(self.all_custom_fields), len(self.custom_fields) + len(self.interview_fields))
        previous = "to_time"
        for field in self.interview_fields:
            self.assertEqual(field["insert_after"], previous, field["fieldname"])
            self.assertEqual(field["name"], "Interview-" + field["fieldname"])
            self.assertTrue(field["fieldname"].startswith("hr_"))
            self.assertEqual(field["read_only"], 1, field["fieldname"])
            previous = field["fieldname"]
        self.assertEqual([f["fieldname"] for f in self.interview_fields][:3], ["hr_mode", "hr_place", "hr_cancelled"])

    def test_old_combined_address_field_is_gone(self):
        fieldnames = {field["fieldname"] for field in self.custom_fields}
        self.assertNotIn("address", fieldnames)
        patches = (PACKAGE_ROOT / "patches.txt").read_text()
        self.assertIn("recruitment_dashboard.patches.v0_2.remove_combined_address_field", patches)
        self.assertTrue((PACKAGE_ROOT / "patches" / "v0_2" / "remove_combined_address_field.py").is_file())

    def test_every_uploaded_file_has_an_attach_field(self):
        fields = {field["fieldname"]: field for field in self.custom_fields}
        api_source = (PACKAGE_ROOT / "api.py").read_text()
        for slot in ("marksheet", "degree", "bedctet", "experience"):
            for position in (1, 2):
                name = f"doc_{slot}_{position}"
                with self.subTest(field=name):
                    self.assertEqual(fields[name]["fieldtype"], "Attach")
        self.assertEqual(fields["applicant_photo"]["fieldtype"], "Attach Image")
        self.assertEqual(fields["declaration_signature"]["fieldtype"], "Attach Image")
        # The CV goes into HRMS's own resume_attachment field.
        self.assertIn('("doc_cv", 1): "resume_attachment"', api_source)

    def test_every_proof_slot_has_an_attach_field(self):
        sys.path.insert(0, str(PACKAGE_ROOT.parent))
        from recruitment_dashboard.ingest_security import PROOF_SLOTS

        fields = {field["fieldname"]: field for field in self.custom_fields}
        self.assertEqual(len(PROOF_SLOTS), 21)
        for slot in PROOF_SLOTS:
            with self.subTest(field=slot):
                self.assertEqual(fields[slot]["fieldtype"], "Attach")
        api_source = (PACKAGE_ROOT / "api.py").read_text()
        self.assertIn("ATTACH_FIELDS[(_slot, 1)] = _slot", api_source)

    def test_declaration_and_submission_metadata_are_read_only(self):
        fields = {field["fieldname"]: field for field in self.custom_fields}
        for name in (
            "declaration_text_version", "declaration_text", "declaration_accepted",
            "declaration_typed_name", "declaration_signature", "submission_uuid",
            "reference_number", "form_version", "job_category", "submitted_at",
            "received_at", "submitted_ip",
        ):
            with self.subTest(field=name):
                self.assertEqual(fields[name].get("read_only"), 1)

    def test_tables_link_to_child_doctypes(self):
        fields = {field["fieldname"]: field for field in self.custom_fields}

        self.assertEqual(fields["qualifications"]["fieldtype"], "Table")
        self.assertEqual(fields["qualifications"]["options"], "Applicant Qualification")
        self.assertEqual(fields["experiences"]["fieldtype"], "Table")
        self.assertEqual(fields["experiences"]["options"], "Applicant Experience")

        for name, doctype in self.doctypes.items():
            self.assertEqual(doctype["doctype"], "DocType")
            self.assertEqual(doctype["name"], name)
            self.assertEqual(doctype["istable"], 1)

    def test_required_qualification_and_experience_fields_exist(self):
        qualification_fields = {
            field["fieldname"]
            for field in self.doctypes["Applicant Qualification"]["fields"]
        }
        experience_fields = {
            field["fieldname"]
            for field in self.doctypes["Applicant Experience"]["fields"]
        }

        self.assertEqual(
            qualification_fields,
            {
                "level",
                "qualification",
                "board_institute_university",
                "passing_year",
                "percentage_grade",
                "subjects",
            },
        )
        self.assertEqual(
            experience_fields,
            {
                "designation",
                "organization",
                "post_held",
                "from_month",
                "to_month",
                "current",
                "total_months",
                "total",
            },
        )
        for doctype in self.doctypes.values():
            self.assertEqual(doctype["field_order"], [f["fieldname"] for f in doctype["fields"]])

    def test_application_metadata_and_declaration_fields_exist(self):
        fieldnames = {field["fieldname"] for field in self.custom_fields}
        self.assertTrue(
            {
                "date_of_birth",
                "father_husband_name",
                "address_line1",
                "address_line2",
                "city",
                "state",
                "pin_code",
                "is_fresher",
                "total_experience_months",
                "current_ctc_lpa",
                "expected_ctc_lpa",
                "notice_period",
                "talent_pool_consent",
                "form_version",
                "job_category",
                "received_at",
                "declaration_text",
                "declaration_text_version",
                "declaration_accepted",
                "declaration_typed_name",
                "declaration_signature",
                "submitted_at",
                "submitted_ip",
                "submission_uuid",
                "reference_number",
            }.issubset(fieldnames)
        )


if __name__ == "__main__":
    unittest.main()
