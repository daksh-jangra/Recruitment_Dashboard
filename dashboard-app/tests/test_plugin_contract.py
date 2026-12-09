"""Drift guard: the dashboard's limits and choices must match the plugin.

Reads the plugin's PHP source as text (no PHP needed) and compares it with
recruitment_dashboard.ingest_security. A failure means one side changed
without the other.
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dashboard-app"))

from recruitment_dashboard import ingest_security as dashboard  # noqa: E402

PLUGIN = ROOT / "wp-plugin" / "sqf-application-form" / "includes"
CONFIG = (PLUGIN / "class-sqf-config.php").read_text()
VALIDATOR = (PLUGIN / "class-sqf-validator.php").read_text()
OUTBOX = (PLUGIN / "class-sqf-outbox.php").read_text()
UPLOADS = (PLUGIN / "class-sqf-uploads.php").read_text()


def php_const(name):
    match = re.search(rf"const {name}\s*=\s*([0-9_]+);", CONFIG)
    return int(match.group(1).replace("_", ""))


def php_function_body(name):
    start = CONFIG.index(f"function {name}(")
    return CONFIG[start:CONFIG.index("\n\t}", start)]


class PluginContractTests(unittest.TestCase):
    def test_size_and_count_limits_match(self):
        self.assertEqual(php_const("MAX_FILE_BYTES"), dashboard.MAX_FILE_BYTES)
        self.assertEqual(php_const("MAX_TOTAL_BYTES"), dashboard.MAX_TOTAL_BYTES)
        self.assertEqual(php_const("MAX_FILES"), dashboard.MAX_FILES)
        self.assertEqual(php_const("MAX_ADDITIONAL_QUALIFICATIONS"), dashboard.MAX_ADDITIONAL_QUALIFICATIONS)
        self.assertEqual(php_const("MAX_EXPERIENCE_ROWS"), dashboard.MAX_EXPERIENCE_ROWS)
        self.assertEqual(php_const("MAX_CTC_LPA"), dashboard.MAX_CTC_LPA)

    def test_document_slots_match(self):
        body = php_function_body("document_slots")
        slots = dict(re.findall(r"'(doc_[a-z]+)'\s*=>\s*array\(.*?'count' => ([0-9])", body))
        # The dashboard also accepts the proofs and, from the earlier form, the
        # four document slots removed on 2026-12-03.
        self.assertEqual(
            set(slots) | {"signature"} | set(dashboard.PROOF_SLOTS) | set(dashboard.LEGACY_SLOTS),
            set(dashboard.SLOTS),
        )
        self.assertFalse(set(slots) & set(dashboard.LEGACY_SLOTS))
        for slot, count in slots.items():
            with self.subTest(slot=slot):
                self.assertEqual(int(count), dashboard.SLOTS[slot][1])

    def test_proof_slots_match(self):
        # SQF_Config::proof_slots(): one per qualification row, additional
        # qualification and job.
        keys = re.findall(r"'([a-z_]+)'\s*=>\s*array\( 'label'", php_function_body("qualification_rows"))
        plugin = (
            [f"proof_{key}" for key in keys]
            + [f"proof_additional_{n}" for n in range(1, php_const("MAX_ADDITIONAL_QUALIFICATIONS") + 1)]
            + [f"proof_experience_{n}" for n in range(1, php_const("MAX_EXPERIENCE_ROWS") + 1)]
        )
        self.assertEqual(plugin, list(dashboard.PROOF_SLOTS))
        self.assertIn("'proof_' . $key_or_number", php_function_body("proof_slot"))
        self.assertIn("'proof_additional_'", php_function_body("proof_slot"))
        self.assertIn("'proof_experience_'", php_function_body("proof_slot"))

    def test_current_form_sends_proofs(self):
        # The dashboard asks for proofs from every form version except the earlier one.
        version = re.search(r"const FORM_VERSION\s*=\s*'([^']+)'", CONFIG).group(1)
        self.assertNotIn(version, dashboard.LEGACY_FORM_VERSIONS)
        # The plugin's sender still delivers applications saved by the earlier form.
        sender = (PLUGIN / "class-sqf-sender.php").read_text()
        for slot in dashboard.LEGACY_SLOTS:
            with self.subTest(slot=slot):
                self.assertIn(f"'{slot}'", sender)

    def test_choices_match(self):
        notice = re.findall(r"'([^']+)'", php_function_body("notice_periods").split("return", 1)[1])
        self.assertEqual(tuple(notice), dashboard.NOTICE_PERIODS)
        categories = re.findall(r"'([a-z]+)'\s*=>", php_function_body("categories"))
        self.assertEqual(set(categories), dashboard.CATEGORIES)
        fixed = dict(
            (key, None if value == "null" else value.strip("'"))
            for key, value in re.findall(
                r"'([a-z_]+)'\s*=>\s*array\( 'label' => '[^']*', 'short' => '[^']*',(?: 'note' => '[^']*',)? 'fixed_name' => ('[^']*'|null)",
                php_function_body("qualification_rows"),
            )
        )
        self.assertEqual(set(fixed), set(dashboard.FIXED_QUALIFICATIONS))
        # The dashboard may be looser than the form, never stricter: B.Ed. is a
        # fixed name on the form since 2026-12-09, but older files typed it.
        for key, name in dashboard.FIXED_QUALIFICATIONS.items():
            with self.subTest(level=key):
                self.assertIn(name, (None, fixed[key]))
        self.assertEqual(fixed["bed"], "B.Ed.")

    def test_email_limit_fits_the_hrms_field(self):
        # HRMS Job Applicant.email_id is 140 characters; the plugin must not
        # accept longer addresses than the dashboard can store.
        self.assertTrue(re.search(r"strlen\( \$value \) > 140", VALIDATOR), "plugin email limit is not 140")

    def test_drawn_signature_has_no_file_name(self):
        # The dashboard requires original_name null for a drawn signature.
        self.assertTrue(
            re.search(r"\$checked\['source'\]\s*= 'drawn';\s*\$checked\['original_name'\] = null;", UPLOADS),
            "plugin no longer sends original_name null for a drawn signature",
        )

    def test_plugin_refuses_pdfs_the_dashboard_cannot_open(self):
        # pypdf (dashboard) needs "startxref"; the form checks it up front so an
        # applicant is never thanked for a PDF the dashboard will refuse.
        self.assertIn("strpos( substr( $content, -1024 ), 'startxref' )", UPLOADS)

    def test_shared_tricky_text_is_accepted_once_cleaned(self):
        # wp-plugin/tests/tricky_inputs.json: the form removes invisible spaces
        # at both ends (unit.php checks that side); the dashboard must accept
        # what the form sends, and would refuse the text as typed.
        import json

        cases = json.loads((ROOT / "wp-plugin/tests/tricky_inputs.json").read_text(encoding="utf-8"))
        for case in cases["multiline_cleaned"]:
            with self.subTest(typed=case["typed"]):
                self.assertEqual(dashboard._text(case["sent"], "q.subjects", 0, 500, multiline=True), case["sent"])
                with self.assertRaises(dashboard.IngestRequestError):
                    dashboard._text(case["typed"].replace("\r\n", "\n"), "q.subjects", 0, 500, multiline=True)

    def test_shared_tricky_files_get_the_same_answer(self):
        # wp-plugin/tests/tricky_files/ (unit.php checks the form's side):
        # every file the form accepts must pass the dashboard's checks, and
        # every file the form refuses must fail them.
        import json

        try:
            import PIL  # noqa: F401
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf and Pillow not installed on this computer")
        folder = ROOT / "wp-plugin/tests/tricky_files"
        for case in json.loads((folder / "files.json").read_text(encoding="utf-8")):
            content = (folder / case["name"]).read_bytes()
            with self.subTest(file=case["name"]):
                try:
                    if case["mime"] == dashboard.PDF:
                        dashboard.inspect_pdf(content, "doc_cv")
                    else:
                        dashboard.inspect_image(content, case["mime"], "doc_photo")
                    accepted = True
                except dashboard.IngestRequestError:
                    accepted = False
                self.assertEqual(accepted, case["accepted"])

    def test_plugin_email_rule_is_the_dashboards(self):
        # The form uses Frappe's email pattern so it never accepts an address
        # the dashboard refuses (local-frappe/tests/test_ingest_e2e.py checks
        # the shared list against Frappe itself).
        self.assertIn("const EMAIL_LOCAL", VALIDATOR)
        self.assertIn("const EMAIL_DOMAIN", VALIDATOR)

    def test_outbox_schema_name_matches(self):
        self.assertIn(f"'schema'          => '{dashboard.SCHEMA}'", OUTBOX)


if __name__ == "__main__":
    unittest.main()
