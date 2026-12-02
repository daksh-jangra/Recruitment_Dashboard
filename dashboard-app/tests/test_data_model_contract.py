import json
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
        cls.custom_fields = load_json(
            PACKAGE_ROOT / "fixtures" / "custom_field.json"
        )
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
            "qualifications_section": "address",
            "experience_section": "qualifications",
            "declaration_section": "experiences",
            "submission_metadata_section": "declaration_signature",
        }

        for fieldname, insert_after in expected_insertions.items():
            with self.subTest(fieldname=fieldname):
                self.assertEqual(fields[fieldname]["insert_after"], insert_after)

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
                "from_date",
                "to_date",
                "total",
            },
        )

    def test_application_metadata_and_declaration_fields_exist(self):
        fieldnames = {field["fieldname"] for field in self.custom_fields}
        self.assertTrue(
            {
                "date_of_birth",
                "father_husband_name",
                "address",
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
