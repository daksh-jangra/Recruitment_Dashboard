"""Create the HR-screen roles. Runs after install and after every migrate.

Each role:
  - has no Desk access, so its users are Frappe "Website Users" and Frappe
    itself refuses them at /app (frappe/www/app.py);
  - lands on /hiring after sign-in (Role.home_page, read first by
    frappe.website.utils.get_home_page);
  - gets no document permissions at all. The HR screen reads data through
    our own methods, which check the role (hiring/api.py).

Two-factor sign-in for these roles is switched on in checkpoint 7.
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


def after_migrate():
    ensure_roles()
    ensure_interview_rounds()
    ensure_hrms_reminders_off()
    ensure_no_erpnext_email_footer()
