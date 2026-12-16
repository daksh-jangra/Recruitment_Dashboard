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

    def test_director_is_an_hr_admin_shown_as_director(self):
        director = [rules.ADMIN, rules.DIRECTOR]
        self.assertEqual(rules.role_label(director), "Director")
        self.assertEqual(rules.role_label(list(reversed(director)) + ["All"]), "Director")
        # Exactly the HR Admin's menu and powers.
        self.assertEqual(rules.menu_for(director), rules.menu_for([rules.ADMIN]))
        self.assertEqual(rules.applicant_sections(director), rules.applicant_sections([rules.ADMIN]))
        for allowed in (rules.UNDO_REJECT_ROLES, rules.REGENERATE_ROLES, rules.STAGE_ROLES, rules.REVEAL_ROLES):
            self.assertTrue(rules.has_any(director, allowed))
        self.assertTrue(rules.can_open("settings", director))
        # The role is created and listed with the others, under its own name.
        self.assertIn(rules.DIRECTOR, rules.HIRING_ROLES)
        self.assertNotIn(rules.DIRECTOR, rules.ROLE_LABELS)

    def test_director_alone_gives_no_access(self):
        alone = [rules.DIRECTOR]
        self.assertEqual(rules.hiring_roles(alone), [])
        self.assertEqual(rules.role_label(alone), "")
        self.assertEqual(rules.menu_for(alone), [])
        self.assertFalse(rules.can_open("home", alone))
        self.assertFalse(rules.has_any(alone, rules.STAGE_ROLES))
        # The label never turns a Manager into a "Director".
        self.assertEqual(rules.role_label([rules.MANAGER, rules.DIRECTOR]), "HR Manager")

    def test_menus_match_the_approved_plan(self):
        def keys(roles):
            return [key for key, _path, _label in rules.menu_for(roles)]

        self.assertEqual(keys([ADMIN]), ["home", "applications", "interviews", "audit", "settings"])
        self.assertEqual(keys([MANAGER]), ["home", "applications", "interviews", "audit"])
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
        # Standard CV (2026-12-07).
        self.assertEqual(rules.screen_for_path("/hiring/applications/SQF-261202-7K3M9Q/cv"), "cv")
        self.assertEqual(rules.reference_from_path("/hiring/applications/SQF-261202-7K3M9Q/cv"), "SQF-261202-7K3M9Q")
        self.assertIsNone(rules.screen_for_path("/hiring/applications/SQF-261202-7K3M9Q/cv/x"))
        self.assertIsNone(rules.screen_for_path("/hiring/applications/not-a-ref/cv"))
        self.assertEqual(rules.SCREEN_ACCESS["cv"], rules.SCREEN_ACCESS["applicant"])
        self.assertNotIn(rules.INTERVIEWER, rules.SCREEN_ACCESS["cv"])
        self.assertEqual(rules.MENU_PARENT["cv"], "applications")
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
        args = rules.parse_list_args({"stage": "On hold", "teaching": "both", "exp_min": "2",
                                      "exp_max": "10", "applied": "week", "sort": "name",
                                      "order": "asc", "page": "3", "q": " Meera "})
        self.assertEqual(args["stage"], "On hold")
        self.assertEqual(args["teaching"], "both")
        self.assertEqual((args["exp_min"], args["exp_max"], args["page"], args["q"]), (2, 10, 3, "Meera"))

    def test_list_args_refuses_bad_values(self):
        bad = [{"stage": "Hired"}, {"teaching": "maybe"}, {"teaching": "yes"}, {"teaching": "BOTH"}, {"exp_min": "-1"}, {"exp_max": "1e3"},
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

    def test_sign_in_style_link_carries_the_app_version(self):
        # A new version number in the link makes browsers fetch the updated
        # sign-in style instead of reusing a saved copy.
        init = (PACKAGE_ROOT / "__init__.py").read_text(encoding="utf-8")
        version = init.split('"')[1]
        self.assertEqual(self.hooks["web_include_css"],
                         [f"/assets/recruitment_dashboard/hiring/login.css?v={version}"])
        self.assertEqual(self.hooks["web_include_js"],
                         [f"/assets/recruitment_dashboard/hiring/login.js?v={version}"])

    def test_guard_and_role_setup_are_hooked(self):
        self.assertIn("recruitment_dashboard.hiring.guard.before_request", self.hooks["before_request"])
        self.assertIn("recruitment_dashboard.hiring.setup.after_migrate", self.hooks["after_migrate"])
        setup_py = (PACKAGE_ROOT / "hiring" / "setup.py").read_text()
        self.assertIn("ensure_roles()", setup_py.split("def after_migrate")[1])
        self.assertIn("recruitment_dashboard.hiring.interviews.send_reminders", self.hooks["scheduler_events"]["cron"]["*/5 * * * *"])
        # Checkpoint 8: the nightly clean-out runs on the long queue.
        self.assertEqual(self.hooks["scheduler_events"]["daily_long"], ["recruitment_dashboard.hiring.retention.run_clean_out"])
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

    def test_scan_disabled_switch_defaults_to_scanning_on(self):
        # documents.py needs Frappe, so load only scanning_disabled() from its source.
        import os

        src = (PACKAGE_ROOT / "hiring" / "documents.py").read_text()
        fn = next(n for n in ast.parse(src).body
                  if isinstance(n, ast.FunctionDef) and n.name == "scanning_disabled")
        ns = {"os": os}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "documents.py", "exec"), ns)
        scanning_disabled = ns["scanning_disabled"]

        old = os.environ.pop("RECRUITMENT_SCAN_DISABLED", None)
        try:
            self.assertFalse(scanning_disabled())  # unset: scanning stays on
            for off in ("1", "true", "YES", " on "):
                os.environ["RECRUITMENT_SCAN_DISABLED"] = off
                self.assertTrue(scanning_disabled(), off)
            for on in ("", "0", "false", "no", "off", "disabled"):
                os.environ["RECRUITMENT_SCAN_DISABLED"] = on
                self.assertFalse(scanning_disabled(), on)
        finally:
            os.environ.pop("RECRUITMENT_SCAN_DISABLED", None)
            if old is not None:
                os.environ["RECRUITMENT_SCAN_DISABLED"] = old

    def test_record_template_escapes_every_value(self):
        import re

        html = (PACKAGE_ROOT / "templates" / "hiring" / "record.html").read_text(encoding="utf-8")
        for expr in re.findall(r"{{(.*?)}}", html):
            if expr.strip().startswith('"'):
                continue  # fixed text chosen by the template
            self.assertIn("| e", expr, expr)
        self.assertNotIn("salary", html.replace("salary is left out", ""))



class StageAndInterviewRulesTest(unittest.TestCase):
    """Checkpoint 5: stage buttons, rounds, reasons, ratings, interviewer limits."""

    def test_interviewer_candidate_route(self):
        self.assertEqual(rules.screen_for_path("/hiring/interviews/SQF-261201-9PQX3T"), "interview_candidate")
        self.assertEqual(rules.reference_from_path("/hiring/interviews/SQF-261201-9PQX3T"), "SQF-261201-9PQX3T")
        for bad in ("/hiring/interviews/x", "/hiring/interviews/SQF-261201-9PQX3T/documents",
                    "/hiring/interviews/sqf-261201-9pqx3t"):
            self.assertIsNone(rules.screen_for_path(bad), bad)
        self.assertEqual(rules.screen_for_path("/hiring/interviews"), "interviews")
        self.assertEqual(rules.SCREEN_ACCESS["interview_candidate"], {ADMIN, MANAGER, INTERVIEWER})

    def test_only_hr_admin_and_manager_move_stages(self):
        for role in (INTERVIEWER, AUDITOR):
            self.assertEqual(rules.allowed_moves("Under review", [role]), ())
        self.assertEqual(rules.allowed_moves("Under review", [MANAGER]), ("Shortlisted", "Rejected", "On hold"))
        self.assertEqual(rules.UNDO_REJECT_ROLES, {ADMIN})

    def test_moves_never_skip_or_reach_interview_by_button(self):
        order = list(rules.STAGES)
        for stage, targets in rules.STAGE_MOVES.items():
            self.assertNotIn("Interview", targets, stage)
            for target in targets:
                if target not in ("Rejected", "On hold"):
                    self.assertEqual(order.index(target), order.index(stage) + 1 if stage != "Shortlisted" else None, (stage, target))
        self.assertEqual(rules.STAGE_MOVES["Rejected"], ())
        self.assertEqual(rules.STAGE_MOVES["Joined"], ())
        self.assertEqual(set(rules.STAGE_MOVES), set(rules.STAGES))
        self.assertEqual(set(rules.HRMS_STATUS), set(rules.STAGES))

    def test_reasons(self):
        self.assertEqual(rules.check_reason("Position filled", ""), None)
        self.assertTrue(rules.check_reason("", ""))
        self.assertTrue(rules.check_reason("Because", ""))
        self.assertTrue(rules.check_reason("Other", "  "))
        self.assertIsNone(rules.check_reason("Other", "Moved city"))
        self.assertTrue(rules.check_reason("Other", "x" * 501))
        self.assertTrue(rules.check_reason("Other", "ring 98765 43210"))

    def test_ratings(self):
        for good, value in (("1", 1), ("5", 5), (3, 3)):
            self.assertEqual(rules.check_rating(good), value)
        for bad in ("0", "6", "3.5", "", None, "four", "04", True, -1):
            self.assertIsNone(rules.check_rating(bad), bad)

    def test_rounds(self):
        self.assertEqual(rules.rounds_for_category("academic"), ("Demo class", "Panel"))
        self.assertEqual(rules.rounds_for_category("unknown"), ("Panel",))
        for rounds in rules.ROUNDS_BY_CATEGORY.values():
            for name in rounds:
                self.assertIn(name, rules.ROUNDS)
        for skills in rules.ROUNDS.values():
            self.assertEqual(len(skills), 3)

    def test_interviewer_sees_cv_and_certificates_only(self):
        self.assertNotIn("photo", rules.INTERVIEWER_SLOTS)
        self.assertNotIn("signature", rules.INTERVIEWER_SLOTS)
        self.assertIn("cv", rules.INTERVIEWER_SLOTS)
        self.assertLessEqual(rules.INTERVIEWER_SLOTS, set(rules.SLOT_BY_KEY))
        self.assertEqual(rules.INTERVIEWER_ACCESS_DAYS, 30)


class CalendarFileTest(unittest.TestCase):
    """hiring/ics.py: RFC 5545 escaping, folding and UTC times."""

    def setUp(self):
        from datetime import datetime, timedelta, timezone

        from recruitment_dashboard.hiring import ics

        self.ics = ics
        ist = timezone(timedelta(hours=5, minutes=30))
        self.args = dict(uid="HR-INT-2026-0001@hr.localhost", sequence=2, method="REQUEST",
                         start=datetime(2026, 12, 4, 11, 0, tzinfo=ist), end=datetime(2026, 12, 4, 11, 45, tzinfo=ist),
                         stamp=datetime(2026, 12, 3, 9, 0, tzinfo=ist), summary="Interview: TGT, Science (SQF-1)",
                         description="Round: Demo class\nPlace: Room 12; Block A", location="Room 12, Block A",
                         organizer="hiring@example.test", attendee="a@example.test")

    def test_request(self):
        text = self.ics.build(**self.args)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertIn("DTSTART:20261204T053000Z", text)
        self.assertIn("DTEND:20261204T061500Z", text)
        self.assertIn("SEQUENCE:2", text)
        self.assertIn("METHOD:REQUEST", text)
        self.assertIn("STATUS:CONFIRMED", text)
        self.assertIn("SUMMARY:Interview: TGT\\, Science (SQF-1)", text)
        self.assertIn("LOCATION:Room 12\\, Block A", text)
        self.assertEqual(text.count("ATTENDEE"), 1)

    def test_cancel(self):
        text = self.ics.build(**dict(self.args, method="CANCEL"))
        self.assertIn("METHOD:CANCEL", text)
        self.assertIn("STATUS:CANCELLED", text)
        with self.assertRaises(ValueError):
            self.ics.build(**dict(self.args, method="PUBLISH"))

    def test_fold_long_lines_without_splitting_characters(self):
        line = "DESCRIPTION:" + "पाठ" * 40
        folded = self.ics.fold(line)
        for part in folded.split("\r\n"):
            self.assertLessEqual(len(part.encode("utf-8")), 75)
        self.assertEqual(folded.replace("\r\n ", ""), line)

    def test_escape_cannot_inject_new_properties(self):
        self.assertEqual(self.ics.escape("a\nATTENDEE:mailto:x@y"), "a\\nATTENDEE:mailto:x@y")
        self.assertEqual(self.ics.escape("a;b,c\\"), "a\\;b\\,c\\\\")


class EmailsAndSavedFiltersTest(unittest.TestCase):
    """Checkpoint 6: standard emails, saved filters, talent-pool filter."""

    @classmethod
    def setUpClass(cls):
        tree = ast.parse((PACKAGE_ROOT / "hiring" / "notify.py").read_text(encoding="utf-8"))
        consts = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                try:
                    consts[node.targets[0].id] = ast.literal_eval(node.value)
                except ValueError:
                    pass
        cls.notify = consts

    def test_email_wording_only_uses_job_and_reference(self):
        import string
        for kind, (_label, subject, paragraphs) in self.notify["TEMPLATES"].items():
            used = {f for text in (subject,) + paragraphs for _l, f, _s, _c in string.Formatter().parse(text) if f}
            self.assertLessEqual(used, {"job", "ref"}, kind)
            self.assertIn("{ref}", subject, kind)

    def test_rejection_email_never_mentions_a_reason(self):
        _label, _subject, paragraphs = self.notify["TEMPLATES"]["not_selected"]
        text = " ".join(paragraphs).lower()
        for reason in rules.REJECT_REASONS:
            self.assertNotIn(reason.lower(), text)
        self.assertNotIn("reason", text)

    def test_stage_emails_match_the_agreed_tick_boxes(self):
        self.assertEqual(self.notify["STAGE_EMAILS"],
                         {"Shortlisted": "shortlisted", "Rejected": "not_selected", "Offer sent": "offer"})

    def test_talent_pool_filter(self):
        self.assertEqual(rules.parse_list_args({"talent": "yes"})["talent"], "yes")
        self.assertEqual(rules.parse_list_args({})["talent"], "")
        for bad in ("maybe", "1", "YES"):
            with self.assertRaises(ValueError):
                rules.parse_list_args({"talent": bad})

    def test_saved_filter_keeps_only_real_choices(self):
        parsed = rules.parse_list_args({"stage": "active", "teaching": "ctet", "exp_min": "2", "sort": "applied",
                                        "order": "desc", "page": "3"})
        self.assertEqual(rules.saved_filter_values(parsed), {"teaching": "ctet", "exp_min": "2"})
        parsed = rules.parse_list_args({"stage": "Shortlisted", "sort": "name", "order": "desc", "talent": "no"})
        self.assertEqual(rules.saved_filter_values(parsed),
                         {"stage": "Shortlisted", "sort": "name", "order": "desc", "talent": "no"})
        self.assertNotIn("page", rules.SAVED_FILTER_KEYS)

    def test_old_ctet_and_bed_filters_are_gone(self):
        for key in ("ctet", "bed"):
            self.assertNotIn(key, rules.SAVED_FILTER_KEYS)
        self.assertEqual(rules.parse_list_args({})["teaching"], "")
        self.assertNotIn("ctet", rules.parse_list_args({}))

    def test_filters_saved_before_the_change_are_converted(self):
        up = rules.upgrade_saved_filter
        self.assertEqual(up({"ctet": "yes", "bed": "yes", "exp_min": "2"}), {"teaching": "both", "exp_min": "2"})
        self.assertEqual(up({"ctet": "yes", "bed": "no"}), {"teaching": "ctet"})
        self.assertEqual(up({"ctet": "no", "bed": "yes"}), {"teaching": "bed"})
        # No exact match in the new choices: the teaching part is dropped.
        self.assertEqual(up({"ctet": "yes", "job": "x"}), {"job": "x"})
        self.assertEqual(up({"ctet": "no", "bed": "no"}), {})
        self.assertEqual(up({"teaching": "bed", "talent": "yes"}), {"teaching": "bed", "talent": "yes"})
        for old in ({"ctet": "yes", "bed": "yes"}, {"ctet": "yes"}, {"bed": "no"}):
            # Whatever comes out is a valid filter today.
            rules.parse_list_args(up(old))

    def test_saved_filter_names(self):
        self.assertIsNone(rules.check_filter_label("TGT with CTET, 2+ years"))
        self.assertIsNotNone(rules.check_filter_label(""))
        self.assertIsNotNone(rules.check_filter_label("   "))
        self.assertIsNotNone(rules.check_filter_label("x" * 61))
        self.assertIsNone(rules.check_filter_label("x" * 60))
        self.assertIsNotNone(rules.check_filter_label("Call 98765 43210"))
        self.assertEqual(rules.MAX_SAVED_FILTERS, 20)

    def test_saved_filter_doctype_has_no_desk_permissions(self):
        doctype = json.loads((PACKAGE_ROOT / "recruitment_dashboard" / "doctype" / "hiring_saved_filter"
                              / "hiring_saved_filter.json").read_text(encoding="utf-8"))
        self.assertEqual(doctype["permissions"], [])
        fields = {f["fieldname"]: f for f in doctype["fields"]}
        self.assertEqual(fields["user"]["options"], "User")
        self.assertEqual(fields["label"]["length"], 60)

    def test_history_has_the_email_events(self):
        event = json.loads((PACKAGE_ROOT / "recruitment_dashboard" / "doctype" / "hiring_event"
                            / "hiring_event.json").read_text(encoding="utf-8"))
        options = next(f["options"] for f in event["fields"] if f["fieldname"] == "event").split("\n")
        for name in ("Email sent", "Email held", "Email withdrawn", "Applied again"):
            self.assertIn(name, options)


class AuditAndSignInTest(unittest.TestCase):
    """Checkpoint 7: audit log filters and sign-in settings."""

    def test_audit_filters(self):
        args = rules.parse_audit_args({"who": "hr.admin@example.test", "kind": "sign_in",
                                       "reference": "sqf-261203-ab12cd", "date_from": "2026-12-01",
                                       "date_to": "2026-12-03", "page": "2"})
        self.assertEqual(args["reference"], "SQF-261203-AB12CD")
        self.assertEqual(args["page"], 2)
        self.assertEqual(rules.parse_audit_args({})["kind"], "")
        for bad in ({"kind": "everything"}, {"reference": "SQF-1"}, {"reference": "x' or 1=1"},
                    {"date_from": "03/12/2026"}, {"date_from": "2026-12-04", "date_to": "2026-12-03"},
                    {"page": "0"}, {"page": "-1"}, {"who": "x" * 141}):
            with self.assertRaises(ValueError, msg=bad):
                rules.parse_audit_args(bad)

    def test_every_history_event_is_in_an_audit_group(self):
        event = json.loads((PACKAGE_ROOT / "recruitment_dashboard" / "doctype" / "hiring_event"
                            / "hiring_event.json").read_text(encoding="utf-8"))
        options = next(f["options"] for f in event["fields"] if f["fieldname"] == "event").split("\n")
        grouped = {a for actions in rules.AUDIT_KINDS.values() for a in actions}
        self.assertEqual(set(options) - grouped, set())
        self.assertEqual(set(rules.AUDIT_KINDS), set(rules.AUDIT_KIND_LABELS))

    def test_audit_screen_roles_match_the_approved_plan(self):
        self.assertEqual(rules.SCREEN_ACCESS["audit"], {ADMIN, MANAGER, AUDITOR})
        self.assertEqual(rules.SCREEN_ACCESS["settings"], {ADMIN})

    def test_sign_in_settings_are_the_agreed_ones(self):
        tree = ast.parse((PACKAGE_ROOT / "hiring" / "setup.py").read_text(encoding="utf-8"))
        consts = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                  and n.targets[0].id in ("SIGN_IN", "AUDIT_DAYS")}
        self.assertEqual(consts["SIGN_IN"], {
            "enable_two_factor_auth": 1, "two_factor_method": "Email", "otp_issuer_name": "Sequoia HR",
            "login_with_email_link": 0, "allow_consecutive_login_attempts": 4,
            "allow_login_after_fail": 600, "session_expiry": "08:00"})
        self.assertEqual(consts["AUDIT_DAYS"], 730)
        setup_py = (PACKAGE_ROOT / "hiring" / "setup.py").read_text()
        self.assertIn("ensure_sign_in_security()", setup_py.split("def after_migrate")[1])

    def test_lockout_hook_is_registered(self):
        tree = ast.parse((PACKAGE_ROOT / "hooks.py").read_text(encoding="utf-8"))
        hooks = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
                 if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        self.assertIn("recruitment_dashboard.hiring.audit.record_lockout", hooks["after_request"])


class CleanOutRules(unittest.TestCase):
    """Checkpoint 8: the agreed periods and reasons (2026-12-03)."""

    def test_periods(self):
        self.assertEqual((rules.KEEP_REJECTED_MONTHS, rules.KEEP_TALENT_POOL_MONTHS, rules.LIST_UNDECIDED_MONTHS),
                         (12, 24, 12))
        self.assertIn("12 months", rules.KEEP_RULE_TEXT["rejected"])
        self.assertIn("24 months", rules.KEEP_RULE_TEXT["talent"])

    def test_reasons_are_a_fixed_list(self):
        self.assertEqual(rules.DELETE_REASONS, {"asked": "Applicant asked", "other": "Other"})

    def test_joined_and_rejected_are_never_undecided(self):
        self.assertNotIn("Joined", rules.ACTIVE_STAGES)
        self.assertNotIn("Rejected", rules.ACTIVE_STAGES)

    def test_audit_log_can_show_deletions(self):
        self.assertEqual(rules.AUDIT_KINDS["deleted"], ("Application deleted",))
        self.assertEqual(rules.AUDIT_KIND_LABELS["deleted"], "Deleted applications")


class TalentPoolPeriodMatches(unittest.TestCase):
    """2026-12-07: what applicants are told about the talent pool must match
    how long the dashboard keeps them (24 months)."""

    def test_every_text_says_the_kept_period(self):
        months = f"{rules.KEEP_TALENT_POOL_MONTHS} months"
        places = {
            "form tick box": PROJECT_ROOT / "wp-plugin/sqf-application-form/includes/class-sqf-config.php",
            "form privacy note": PROJECT_ROOT / "wp-plugin/sqf-application-form/includes/class-sqf-form.php",
            "applicant email": PACKAGE_ROOT / "hiring/notify.py",
            "applicant page": PACKAGE_ROOT / "public/hiring/hiring.js",
            "PDF record": PACKAGE_ROOT / "templates/hiring/record.html",
        }
        for where, path in places.items():
            with self.subTest(where=where):
                self.assertIn(months, path.read_text(encoding="utf-8"))
        label = next(f["label"] for f in json.loads((PACKAGE_ROOT / "fixtures/custom_field.json").read_text())
                     if f.get("fieldname") == "talent_pool_consent")
        self.assertIn(f"{rules.KEEP_TALENT_POOL_MONTHS} Months", label)

    def test_no_text_still_says_12_months_for_the_talent_pool(self):
        old = ("on file for 12 months", "12 months and may contact you", "or longer only if you tick")
        for path in [PACKAGE_ROOT / "hiring/notify.py", PACKAGE_ROOT / "public/hiring/hiring.js",
                     PACKAGE_ROOT / "templates/hiring/record.html",
                     PROJECT_ROOT / "wp-plugin/sqf-application-form/includes/class-sqf-config.php",
                     PROJECT_ROOT / "wp-plugin/sqf-application-form/includes/class-sqf-form.php"]:
            text = path.read_text(encoding="utf-8")
            for phrase in old:
                with self.subTest(file=path.name, phrase=phrase):
                    self.assertNotIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
