"""Unit tests for the HR screen's access rules (no Frappe site needed).

The same rules are enforced on the live site by hiring/guard.py, hiring/api.py
and www/hiring.py; local-frappe/tests/test_hiring_access.py proves that over
HTTP for each role.
"""

import ast
import json
import sys
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = APP_ROOT / "recruitment_dashboard"
PROJECT_ROOT = APP_ROOT.parent
sys.path.insert(0, str(APP_ROOT))

from recruitment_dashboard.hiring import rules  # noqa: E402

ADMIN, MANAGER, INTERVIEWER, AUDITOR = (
    "Hiring Admin", "Hiring Manager", "Hiring Interviewer", "Hiring Auditor",
)


class RoleTests(unittest.TestCase):
    def test_role_names_do_not_reuse_built_in_desk_roles(self):
        # These exist in Frappe/ERPNext/HRMS with Desk access.
        for built_in in ("HR Manager", "HR User", "Interviewer", "Auditor", "System Manager"):
            self.assertNotIn(built_in, rules.HIRING_ROLES)

    def test_labels_shown_on_screen(self):
        self.assertEqual(
            rules.ROLE_LABELS,
            {ADMIN: "HR Admin", MANAGER: "HR Manager", INTERVIEWER: "Interviewer", AUDITOR: "Auditor"},
        )

    def test_menus_match_the_approved_plan(self):
        def keys(roles):
            return [key for key, _path, _label in rules.menu_for(roles)]

        self.assertEqual(keys([ADMIN]), ["home", "applications", "interviews", "settings"])
        self.assertEqual(keys([MANAGER]), ["home", "applications", "interviews"])
        self.assertEqual(keys([INTERVIEWER]), ["interviews"])
        self.assertEqual(keys([AUDITOR]), ["home", "applications", "audit"])
        self.assertEqual(keys(["System Manager", "Guest"]), [])
        self.assertEqual(rules.menu_for([INTERVIEWER])[0][2], "My interviews")
        self.assertEqual(rules.menu_for([ADMIN])[2][2], "Interviews")

    def test_every_menu_item_can_be_opened_by_that_role(self):
        for role, keys in rules.MENUS.items():
            for key in keys:
                with self.subTest(role=role, screen=key):
                    self.assertTrue(rules.can_open(key, [role]))

    def test_screen_access(self):
        self.assertTrue(rules.can_open("settings", [ADMIN]))
        for role in (MANAGER, INTERVIEWER, AUDITOR):
            self.assertFalse(rules.can_open("settings", [role]))
        self.assertFalse(rules.can_open("home", [INTERVIEWER]))
        self.assertFalse(rules.can_open("applications", [INTERVIEWER]))
        self.assertFalse(rules.can_open("interviews", [AUDITOR]))
        self.assertFalse(rules.can_open("home", ["System Manager", "All"]))
        self.assertFalse(rules.can_open("unknown", [ADMIN]))

    def test_landing_screen(self):
        self.assertEqual(rules.landing_screen([MANAGER]), "home")
        self.assertEqual(rules.landing_screen([INTERVIEWER]), "interviews")

    def test_screen_for_path(self):
        self.assertEqual(rules.screen_for_path("/hiring"), "home")
        self.assertEqual(rules.screen_for_path("/hiring/"), "home")
        self.assertEqual(rules.screen_for_path("/"), "home")
        self.assertEqual(rules.screen_for_path("/hiring/applications"), "applications")
        self.assertIsNone(rules.screen_for_path("/hiring/nope"))
        self.assertIsNone(rules.screen_for_path("/hiring/applications/x"))
        self.assertEqual(rules.screen_for_path("/hiring/applications/SQF-261202-7K3M9Q"), "applicant")
        self.assertEqual(rules.reference_from_path("/hiring/applications/SQF-261202-7K3M9Q"), "SQF-261202-7K3M9Q")
        self.assertIsNone(rules.screen_for_path("/hiring/applications/candidate@example.invalid"))
        self.assertIsNone(rules.screen_for_path("/hiring/applications/SQF-261202-7K3M9Q/x"))
        self.assertIsNone(rules.reference_from_path("/hiring/applications"))


class GuardRuleTests(unittest.TestCase):
    ALLOWED = (
        "/", "/login", "/hiring", "/hiring/", "/hiring/applications", "/assets/recruitment_dashboard/hiring/hr.css",
        "/api/method/login", "/api/method/logout", "/api/method/web_logout",
        "/api/method/recruitment_dashboard.hiring.api.get_home",
        "/api/method/frappe.core.doctype.user.user.update_password",
        "/update-password",
    )
    BLOCKED = (
        "/app", "/app/job-applicant", "/desk", "/me", "/printview", "/list/job-applicant",
        "/contact", "/about", "/jobs", "/hr/roster", "/backups/x.sql.gz",
        "/private/files/cv.pdf", "/files/x.pdf",
        "/api/resource/Job Applicant", "/api/resource/User",
        "/api/v2/document/Job Applicant/SQF-1", "/api/v1/method/recruitment_dashboard.hiring.api.get_home",
        "/api/v2/method/login",
        "/api/method/frappe.client.get_list", "/api/method/frappe.client.get_value",
        "/api/method/frappe.desk.reportview.get", "/api/method/frappe.desk.form.load.getdoc",
        "/api/method/frappe.desk.search.search_link", "/api/method/run_doc_method",
        "/api/method/upload_file", "/api/method/frappe.auth.get_logged_user",
        "/api/method/recruitment_dashboard.api.ingest",
        "/api/method/recruitment_dashboard.hiring.api.get_home/../x",
        "/api/method/Recruitment_Dashboard.hiring.api.get_home",
        "/hiring/../app", "/hiring//x", "/assets/../app", "relative", "",
    )

    def test_allowed_addresses(self):
        for path in self.ALLOWED:
            with self.subTest(path=path):
                self.assertTrue(rules.is_allowed_request(path))

    def test_blocked_addresses(self):
        for path in self.BLOCKED:
            with self.subTest(path=path):
                self.assertFalse(rules.is_allowed_request(path))

    def test_cmd_calls_are_checked_on_every_address(self):
        # Frappe runs form_dict["cmd"] on any address (frappe/app.py).
        for path in ("/", "/hiring", "/login", "/assets/x.css"):
            with self.subTest(path=path):
                self.assertFalse(rules.is_allowed_request(path, cmd="frappe.client.get_list"))
                self.assertFalse(rules.is_allowed_request(path, cmd="run_doc_method"))
                self.assertTrue(rules.is_allowed_request(path, cmd="logout"))
        self.assertTrue(rules.is_allowed_request("/hiring", cmd=""))
        self.assertTrue(rules.is_allowed_request("/hiring", cmd=None))


class ApplicantFieldRuleTests(unittest.TestCase):
    def test_sections_per_role(self):
        full = {"candidate", "personal", "qualifications", "experience", "salary",
                "documents", "declaration", "notes", "history"}
        self.assertEqual(set(rules.applicant_sections([ADMIN])), full)
        self.assertEqual(set(rules.applicant_sections([MANAGER])), full)
        auditor = rules.applicant_sections([AUDITOR])
        self.assertNotIn("personal", auditor)   # decision 3
        self.assertNotIn("salary", auditor)
        self.assertEqual(rules.applicant_sections([INTERVIEWER]), frozenset())
        self.assertEqual(rules.applicant_sections(["System Manager"]), frozenset())

    def test_only_admin_and_manager_reveal_write_notes_and_auto_review(self):
        for allowed in (rules.REVEAL_ROLES, rules.NOTE_WRITE_ROLES, rules.AUTO_REVIEW_ROLES):
            self.assertEqual(allowed, {ADMIN, MANAGER})

    def test_list_never_has_personal_or_contact_columns(self):
        for field in rules.PERSONAL_FIELDS + ("email_id", "current_ctc_lpa", "expected_ctc_lpa", "name"):
            self.assertNotIn(field, rules.LIST_COLUMNS)

    def test_reference_format(self):
        self.assertTrue(rules.is_reference("SQF-261202-7K3M9Q"))
        for bad in ("candidate@example.invalid", "SQF-261202-7k3m9q", "SQF-261202-7K3M9Q ",
                    "SQF-26120-7K3M9Q", "' or 1=1 --", "", None, 5):
            self.assertFalse(rules.is_reference(bad), bad)

    def test_highest_qualification(self):
        rows = [("class_x", "Class X"), ("class_xii", "Class XII"), ("graduation", "B.Sc."),
                ("bed", "B.Ed."), ("post_graduation", "M.Sc.")]
        self.assertEqual(rules.highest_qualification(rows), "M.Sc.")
        self.assertEqual(rules.highest_qualification(rows[:3]), "B.Sc.")
        self.assertEqual(rules.highest_qualification([("class_x", "Class X")]), "")

    def test_list_args_defaults(self):
        args = rules.parse_list_args({})
        self.assertEqual((args["stage"], args["sort"], args["order"], args["page"]),
                         ("active", "applied", "desc", 1))

    def test_list_args_accepts_valid_values(self):
        args = rules.parse_list_args({"stage": "On hold", "ctet": "yes", "bed": "no", "exp_min": "2",
                                      "exp_max": "10", "applied": "week", "sort": "name",
                                      "order": "asc", "page": "3", "q": " Meera "})
        self.assertEqual(args["stage"], "On hold")
        self.assertEqual((args["exp_min"], args["exp_max"], args["page"], args["q"]), (2, 10, 3, "Meera"))

    def test_list_args_refuses_bad_values(self):
        bad = [{"stage": "Hired"}, {"ctet": "maybe"}, {"exp_min": "-1"}, {"exp_max": "1e3"},
               {"exp_min": "61"}, {"applied": "year"}, {"sort": "email_id"}, {"sort": "date_of_birth"},
               {"order": "desc; drop table x"}, {"page": "0"}, {"page": "abc"},
               {"q": "x" * (rules.MAX_SEARCH_LENGTH + 1)}, {"q": ["a"]}, {"stage": {"a": 1}}]
        for args in bad:
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    rules.parse_list_args(args)


class HooksAndFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse((PACKAGE_ROOT / "hooks.py").read_text(encoding="utf-8"))
        cls.hooks = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        }

    def test_guard_and_role_setup_are_hooked(self):
        self.assertIn("recruitment_dashboard.hiring.guard.before_request", self.hooks["before_request"])
        self.assertIn("recruitment_dashboard.hiring.setup.ensure_roles", self.hooks["after_migrate"])
        self.assertEqual(self.hooks["after_install"], "recruitment_dashboard.hiring.setup.ensure_roles")

    def test_screen_lives_at_hiring_not_hr(self):
        # HRMS already routes /hr/<path> to its roster page (hrms/hooks.py).
        for rule in self.hooks["website_route_rules"]:
            self.assertTrue(rule["from_route"].startswith("/hiring/"), rule)
            self.assertFalse(rule["from_route"].startswith("/hr/"), rule)
        self.assertTrue((PACKAGE_ROOT / "www" / "hiring.html").is_file())
        self.assertTrue((PACKAGE_ROOT / "www" / "hiring.py").is_file())

    def test_screen_stylesheet_matches_the_approved_mockups(self):
        # Design edits are made in design/mockups/hr.css and copied here.
        mockup = (PROJECT_ROOT / "design" / "mockups" / "hr.css").read_bytes()
        screen = (PACKAGE_ROOT / "public" / "hiring" / "hr.css").read_bytes()
        self.assertEqual(screen, mockup, "copy design/mockups/hr.css to public/hiring/hr.css")

    def test_page_is_a_full_document_with_csrf_slot(self):
        html = (PACKAGE_ROOT / "www" / "hiring.html").read_text(encoding="utf-8")
        self.assertIn("</body>", html)  # so Frappe does not wrap it in its website layout
        self.assertIn("<!-- csrf_token -->", html)
        self.assertLess(html.index("window.frappe = window.frappe || {}"), html.index("<!-- csrf_token -->"))

    def test_script_never_writes_html(self):
        js = (PACKAGE_ROOT / "public" / "hiring" / "hiring.js").read_text(encoding="utf-8")
        for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(unsafe, js)

    def test_stage_field_is_last_in_the_chain_with_default_new(self):
        fields = json.loads((PACKAGE_ROOT / "fixtures" / "custom_field.json").read_text(encoding="utf-8"))
        by_name = {field["fieldname"]: field for field in fields}
        stage = by_name["hr_stage"]
        self.assertEqual(stage["default"], "New")
        self.assertEqual(stage["read_only"], 1)
        self.assertEqual(stage["options"].split("\n"), list(rules.STAGES))
        self.assertEqual(stage["fieldtype"], "Select")


class DocumentRulesTest(unittest.TestCase):
    """Checkpoint 4: documents, records and the scanner client."""

    def test_documents_route(self):
        ref = "SQF-261202-AB12CD"
        self.assertEqual(rules.screen_for_path(f"/hiring/applications/{ref}/documents"), "documents")
        self.assertEqual(rules.reference_from_path(f"/hiring/applications/{ref}/documents"), ref)
        self.assertEqual(rules.reference_from_path(f"/hiring/applications/{ref}"), ref)
        for bad in (f"/hiring/applications/{ref}/other", f"/hiring/applications/{ref}/documents/x",
                    "/hiring/applications/sqf-261202-ab12cd/documents", "/hiring/applications/x/documents"):
            self.assertIsNone(rules.screen_for_path(bad), bad)
            self.assertIsNone(rules.reference_from_path(bad), bad)
        self.assertEqual(rules.MENU_PARENT["documents"], "applications")

    def test_access_table(self):
        self.assertEqual(rules.DOCUMENT_ROLES, {rules.ADMIN, rules.MANAGER})
        self.assertEqual(rules.RECORD_ROLES, {rules.ADMIN, rules.MANAGER, rules.AUDITOR})
        self.assertEqual(rules.REGENERATE_ROLES, {rules.ADMIN})
        self.assertNotIn(rules.INTERVIEWER, rules.SCREEN_ACCESS["documents"])
        self.assertFalse(rules.can_open_document([rules.AUDITOR], "cv"))
        self.assertTrue(rules.can_open_document([rules.MANAGER], "cv"))
        self.assertFalse(rules.can_open_document([rules.MANAGER], "../x"))

    def test_slots_and_types(self):
        self.assertEqual(rules.slot_for_key("cv"), ("resume_attachment", "CV / résumé"))
        for bad in (None, "", "CV", "../cv", 5, "resume_attachment"):
            self.assertIsNone(rules.slot_for_key(bad))
        self.assertEqual(rules.file_type("/private/files/a.PDF"), "pdf")
        for bad in (None, "", "/private/files/a", "/private/files/a.html", "/private/files/a.svg", "/private/files/a.pdf.exe"):
            self.assertIsNone(rules.file_type(bad), bad)
        self.assertEqual(set(rules.VIEWABLE_TYPES), {"pdf", "jpg", "jpeg", "png"})

    def test_download_name_never_uses_the_applicants_file_name(self):
        name = rules.download_name("SQF-261202-AB12CD", "cv", "/private/files/My CV (Asha).pdf")
        self.assertEqual(name, "SQF-261202-AB12CD-cv.pdf")

    def test_mask_phone(self):
        self.assertEqual(rules.mask_phone("+91 90000 00025"), "+91 ••••• •••25")
        self.assertEqual(rules.mask_phone(""), "••••")

    def test_scanner_replies(self):
        from recruitment_dashboard.hiring import scanner

        self.assertEqual(scanner.parse_reply("stream: OK"), ("clean", None))
        self.assertEqual(scanner.parse_reply("stream: Win.Test.EICAR_HDB-1 FOUND"), ("infected", "Win.Test.EICAR_HDB-1"))
        for bad in ("", "stream: ERROR", "INSTREAM size limit exceeded. ERROR", "OK", "stream: OKAY"):
            with self.assertRaises(scanner.ScannerUnavailable):
                scanner.parse_reply(bad)

    def test_scanner_needs_an_address(self):
        import os

        from recruitment_dashboard.hiring import scanner

        old = os.environ.pop("RECRUITMENT_CLAMAV_ADDRESS", None)
        try:
            with self.assertRaises(scanner.ScannerUnavailable):
                scanner.address()
            os.environ["RECRUITMENT_CLAMAV_ADDRESS"] = "clamav:3310"
            self.assertEqual(scanner.address(), ("clamav", 3310))
        finally:
            os.environ.pop("RECRUITMENT_CLAMAV_ADDRESS", None)
            if old is not None:
                os.environ["RECRUITMENT_CLAMAV_ADDRESS"] = old

    def test_record_template_escapes_every_value(self):
        import re

        html = (PACKAGE_ROOT / "templates" / "hiring" / "record.html").read_text(encoding="utf-8")
        for expr in re.findall(r"{{(.*?)}}", html):
            if expr.strip().startswith('"'):
                continue  # fixed text chosen by the template
            self.assertIn("| e", expr, expr)
        self.assertNotIn("salary", html.replace("salary is left out", ""))


if __name__ == "__main__":
    unittest.main()
