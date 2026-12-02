"""Request guard: HR accounts may only reach the HR screen and sign-in pages.

Runs on every request through the `before_request` hook, after Frappe has
worked out who is signed in (frappe/app.py init_request in v15.128.0).
Anything outside rules.is_allowed_request is refused with Frappe's normal
permission error (HTTP 403), whatever the address: Desk, /me, print view,
/api/resource, other methods, /private/files, and the older "cmd" calls.

Users without an HR-screen role (Administrator, the ingest service user,
guests) are not affected here; Frappe's own checks apply to them.
"""

import frappe

from recruitment_dashboard.hiring.rules import hiring_roles, is_allowed_request


def before_request():
    session = getattr(frappe.local, "session", None)
    user = getattr(session, "user", None) if session else None
    if not user or user in ("Guest", "Administrator"):
        return
    if not hiring_roles(frappe.get_roles(user)):
        return

    request = frappe.local.request
    cmd = frappe.local.form_dict.get("cmd") if frappe.local.form_dict else None
    if is_allowed_request(request.path, cmd):
        return

    # No address, method name or applicant data in the message.
    raise frappe.PermissionError("This page is not available to HR accounts.")
