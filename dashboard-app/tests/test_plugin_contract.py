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
        self.assertEqual(set(slots) | {"signature"}, set(dashboard.SLOTS))
        for slot, count in slots.items():
            with self.subTest(slot=slot):
                self.assertEqual(int(count), dashboard.SLOTS[slot][1])

    def test_choices_match(self):
        notice = re.findall(r"'([^']+)'", php_function_body("notice_periods").split("return", 1)[1])
        self.assertEqual(tuple(notice), dashboard.NOTICE_PERIODS)
        categories = re.findall(r"'([a-z]+)'\s*=>", php_function_body("categories"))
        self.assertEqual(set(categories), dashboard.CATEGORIES)
        fixed = dict(
            (key, None if value == "null" else value.strip("'"))
            for key, value in re.findall(
                r"'([a-z_]+)'\s*=>\s*array\( 'label' => '[^']*', 'fixed_name' => ('[^']*'|null)",
                php_function_body("qualification_rows"),
            )
        )
        self.assertEqual(fixed, dashboard.FIXED_QUALIFICATIONS)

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

    def test_outbox_schema_name_matches(self):
        self.assertIn(f"'schema'          => '{dashboard.SCHEMA}'", OUTBOX)


if __name__ == "__main__":
    unittest.main()
