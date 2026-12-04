"""Create the HR-screen roles. Runs after install and after every migrate.

Each role:
  - has no Desk access, so its users are Frappe "Website Users" and Frappe
    itself refuses them at /app (frappe/www/app.py);
  - lands on /hiring after sign-in (Role.home_page, read first by
    frappe.website.utils.get_home_page);
  - gets no document permissions at all. The HR screen reads data through
    our own methods, which check the role (hiring/api.py).

Sign-in security (checkpoint 7) is set in ensure_sign_in_security().
"""

import frappe

from recruitment_dashboard.hiring.rules import HIRING_ROLES

HOME_PAGE = "hiring"


WANTED = {"desk_access": 0, "home_page": HOME_PAGE, "disabled": 0}


def ensure_roles():
    changed = False
    for role_name in HIRING_ROLES:
        if frappe.db.exists("Role", role_name):
            role = frappe.get_doc("Role", role_name)
            if all(role.get(key) == value for key, value in WANTED.items()):
                continue
        else:
            role = frappe.new_doc("Role")
            role.role_name = role_name
        role.update(WANTED)
        role.save(ignore_permissions=True)
        changed = True

    # Remove any document permission added to these roles by hand (Customize
    # Form / Role Permissions Manager): the HR screen must stay the only way
    # in. No app ships standard DocPerm rows for these roles.
    for name in frappe.get_all("Custom DocPerm", filters={"role": ["in", HIRING_ROLES]}, pluck="name"):
        frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True, force=True)
        changed = True

    if changed:
        frappe.clear_cache()


def ensure_interview_rounds():
    """The interview rounds and their rating skills (HRMS Interview Round and
    Skill). No designation on a round, so HRMS's "round is only for
    designation X" check never blocks scheduling (checkpoint 1, TODO 4).
    Existing rounds keep any skills added later; missing skills are added."""
    from recruitment_dashboard.hiring.rules import ROUNDS

    for skills in ROUNDS.values():
        for skill in skills:
            if not frappe.db.exists("Skill", skill):
                frappe.get_doc({"doctype": "Skill", "skill_name": skill}).insert(ignore_permissions=True)
    for name, skills in ROUNDS.items():
        if frappe.db.exists("Interview Round", name):
            doc = frappe.get_doc("Interview Round", name)
        else:
            doc = frappe.new_doc("Interview Round")
            doc.round_name = name
        have = {row.skill for row in doc.expected_skill_set}
        for skill in skills:
            if skill not in have:
                doc.append("expected_skill_set", {"skill": skill})
        if doc.is_new() or len(have) != len(doc.expected_skill_set):
            doc.save(ignore_permissions=True)


def ensure_hrms_reminders_off():
    """HRMS's own interview emails name the applicant's internal ID and put every
    address in one email; ours replace them (hiring/interviews.py)."""
    for field in ("send_interview_reminder", "send_interview_feedback_reminder"):
        if frappe.db.get_single_value("HR Settings", field):
            frappe.db.set_single_value("HR Settings", field, 0)


def ensure_no_erpnext_email_footer():
    """Candidates should not see "Sent via ERPNext" under our emails. Frappe reads
    this System Settings value through its defaults (email_body.get_footer)."""
    if not frappe.db.get_single_value("System Settings", "disable_standard_email_footer"):
        frappe.db.set_single_value("System Settings", "disable_standard_email_footer", 1)
    frappe.db.set_default("disable_standard_email_footer", 1)


# Sign-in security (checkpoint 7, decisions 2026-12-03). Frappe 15 System
# Settings fields (frappe/core/doctype/system_settings/system_settings.json).
SIGN_IN = {
    "enable_two_factor_auth": 1,
    "two_factor_method": "Email",          # a 6-digit code by email, valid 5 minutes (frappe/twofactor.py)
    "otp_issuer_name": "Sequoia HR",       # code email subject: "Login Verification Code from Sequoia HR"
    "login_with_email_link": 0,            # the email link signs in WITHOUT the code (www/login.py login_via_key)
    # Locked on the 5th wrong password or code, for 10 minutes. Frappe locks
    # when the count of wrong tries EXCEEDS this number
    # (auth.py LoginAttemptTracker.is_user_allowed: count > max), so 4 = locked
    # after 5 wrong tries.
    "allow_consecutive_login_attempts": 4,
    "allow_login_after_fail": 600,         # seconds
    "session_expiry": "08:00",             # signed out after 8 hours
}
# How long Frappe keeps its sign-in records (Activity Log); the audit log keeps 2 years.
AUDIT_DAYS = 730


def ensure_sign_in_security():
    """Two-step sign-in by email code for every account that signs in with a
    password. Frappe asks for the code when any of the user's roles has
    Role.two_factor_auth (twofactor.two_factor_is_enabled_for_); "All" covers
    every user, as Frappe itself does when 2FA is switched on in System
    Settings. The website's delivery account never signs in with a password
    (api.py checks a signature and calls frappe.set_user), so it is unaffected."""
    changed = False
    for field, value in SIGN_IN.items():
        if frappe.db.get_single_value("System Settings", field) != value:
            frappe.db.set_single_value("System Settings", field, value)
            changed = True
        # Saving System Settings normally also copies each field to the global
        # defaults (SystemSettings.set_defaults), and some readers use that
        # copy: the session length comes from get_global_default("session_expiry")
        # (frappe/sessions.py get_expiry_period).
        if str(frappe.db.get_default(field)) != str(value):
            frappe.db.set_default(field, value)
            changed = True
    if changed:
        frappe.cache.delete_value("system_settings")  # frappe.get_system_settings() cache
    for role in ("All",) + tuple(HIRING_ROLES) + ("Administrator", "System Manager"):
        if frappe.db.exists("Role", role) and not frappe.db.get_value("Role", role, "two_factor_auth"):
            frappe.db.set_value("Role", role, "two_factor_auth", 1)
            changed = True

    log = frappe.get_single("Log Settings")
    entry = next((e for e in log.logs_to_clear if e.ref_doctype == "Activity Log"), None)
    if entry is None or entry.days != AUDIT_DAYS:
        log.register_doctype("Activity Log", AUDIT_DAYS)
        log.save(ignore_permissions=True)
    if changed:
        frappe.clear_cache()


# Largest single file anyone may upload through Frappe's own screens, in MB.
# The site's max_file_size setting (45 MiB, so a full application fits in one
# request: frappe/app.py init_request) would otherwise also become the per-file
# limit for every other upload (frappe/core/api/file.py get_max_file_size).
# 25 MB is Frappe's usual default. Website files are still limited to 5 MB each
# by our own checks (ingest_security.py).
UPLOAD_LIMIT_MB = 25


def ensure_upload_limit():
    if not frappe.db.get_single_value("System Settings", "max_file_size"):
        frappe.db.set_single_value("System Settings", "max_file_size", UPLOAD_LIMIT_MB)
        frappe.clear_cache()


# The sign-in page (Frappe's /login): heading "Login to Sequoia Dashboard"
# and the Sequoia logo instead of ERPNext's. Frappe reads these from Website
# Settings first (frappe/www/login.py: app_name; navbar_settings.get_app_logo:
# app_logo; website_settings.get_website_settings: splash_image, the picture
# shown for a moment after signing in, and favicon, the browser-tab icon).
# Without them it falls back to ERPNext's hooks (app_logo_url, website_context).
SEQUOIA_LOGO = "/assets/recruitment_dashboard/hiring/sequoia-logo.png"
SIGN_IN_PAGE = {
    "app_name": "Sequoia Dashboard",
    "app_logo": SEQUOIA_LOGO,
    "splash_image": SEQUOIA_LOGO,
    "favicon": SEQUOIA_LOGO,
}


def ensure_sign_in_page():
    settings = frappe.get_single("Website Settings")
    if any(settings.get(field) != value for field, value in SIGN_IN_PAGE.items()):
        settings.update(SIGN_IN_PAGE)
        settings.save(ignore_permissions=True)  # on_update clears the website cache


def after_migrate():
    ensure_roles()
    ensure_sign_in_page()
    ensure_sign_in_security()
    ensure_interview_rounds()
    ensure_hrms_reminders_off()
    ensure_no_erpnext_email_footer()
    ensure_upload_limit()
