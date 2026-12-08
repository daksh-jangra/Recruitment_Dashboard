"""Request guard: HR accounts may only reach the HR screen and sign-in pages.

Runs on every request through the `before_request` hook, after Frappe has
worked out who is signed in (frappe/app.py init_request in v15.128.0).
Anything outside rules.is_allowed_request is refused with Frappe's normal
permission error (HTTP 403), whatever the address: Desk, /me, print view,
/api/resource, other methods, /private/files, and the older "cmd" calls.

Users without an HR-screen role (Administrator, the ingest service user,
guests) are not affected here; Frappe's own checks apply to them.

A browser opening a refused page (Desk, for example) gets our own short page,
still HTTP 403, with a link back to the HR screen, instead of Frappe's generic
"Not Permitted" page (review 2026-12-08). Data calls keep the normal error.
"""

import frappe
from werkzeug.exceptions import Forbidden
from werkzeug.wrappers import Response

from recruitment_dashboard import __version__
from recruitment_dashboard.hiring.rules import SCREENS, hiring_roles, is_allowed_request, landing_screen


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

    if _wants_page(request, cmd):
        # frappe/app.py returns an HTTPException as the response itself.
        raise Forbidden(response=Response(_page(frappe.get_roles(user)), status=403, mimetype="text/html"))
    # No address, method name or applicant data in the message.
    raise frappe.PermissionError("This page is not available to HR accounts.")


def _wants_page(request, cmd):
    """A browser asking for a page, not a data call."""
    return (request.method in ("GET", "HEAD") and not cmd and not request.path.startswith("/api/")
            and "text/html" in (request.headers.get("Accept") or ""))


def _page(roles):
    return frappe.render_template("templates/hiring/back_office.html", {
        "back_path": SCREENS[landing_screen(roles)][0],
        "asset_version": __version__,
    })
