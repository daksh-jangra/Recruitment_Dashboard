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
