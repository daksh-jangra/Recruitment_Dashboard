"""The HR screen at /hiring and /hiring/<screen>.

Routing: www/hiring.html is served at /hiring; hooks.website_route_rules
sends /hiring/<path> here too. The template is a complete HTML document
(it contains </body>), so Frappe does not wrap it in its website layout.

Signed-out visitors are sent to Frappe's sign-in page. Users without an HR
role get Frappe's "Not permitted" page. Each screen checks its own roles
(hiring/rules.py); an HR account that opens a screen its role does not have
gets our own "not available" page (HTTP 403) with its menu and a link back,
instead of Frappe's page with a "Login" link (review 2026-12-08). Screen data is loaded by hiring.js from hiring/api.py.
"""

from urllib.parse import urlencode

import frappe

from recruitment_dashboard import __version__
from recruitment_dashboard.hiring.rules import (
    MENU_PARENT,
    SCHEDULE_ROLES,
    SCREENS,
    can_open,
    has_any,
    hiring_roles,
    landing_screen,
    menu_for,
    reference_from_path,
    role_label,
    screen_for_path,
)

no_cache = 1

PLACEHOLDER_NOTES = {}


def _redirect(location):
    frappe.local.flags.redirect_location = location
    raise frappe.Redirect(302)


def get_context(context):
    path = frappe.local.request.path

    if frappe.session.user == "Guest":
        _redirect("/login?" + urlencode({"redirect-to": path if path.startswith("/hiring") else "/hiring"}))

    roles = frappe.get_roles()
    if not hiring_roles(roles):
        raise frappe.PermissionError("Not permitted.")

    screen = screen_for_path(path)
    if screen is None:
        raise frappe.PageDoesNotExistError

    # Interviewers have no Home: send them to their interviews.
    if screen == "home" and not can_open("home", roles):
        _redirect(SCREENS[landing_screen(roles)][0])

    if not can_open(screen, roles):
        return _not_available(context, roles)

    reference = None
    if screen in ("applicant", "documents", "cv", "interview_candidate"):
        reference = reference_from_path(path)
        # 404 for an unknown reference (same answer whatever the reason).
        name = frappe.db.get_value("Job Applicant", {"reference_number": reference}, "name")
        if not name:
            raise frappe.PageDoesNotExistError
        # An Interviewer sees only candidates they interview, for 30 days after
        # the last interview; anyone else gets the same 404 as an unknown one.
        if screen == "interview_candidate" and not has_any(roles, SCHEDULE_ROLES):
            from recruitment_dashboard.hiring.interviews import access_until

            if not access_until(frappe.session.user, name):
                raise frappe.PageDoesNotExistError

    menu = menu_for(roles)
    menu_key = MENU_PARENT.get(screen, screen)
    label = dict((key, item_label) for key, _path, item_label in menu).get(menu_key, SCREENS[menu_key][1])
    _shell(context, roles, screen, menu, menu_key, label, reference)
    return context


def _not_available(context, roles):
    """Our own refusal page for an HR account (403), inside the usual frame."""
    menu = menu_for(roles)
    landing = landing_screen(roles)
    context.http_status_code = 403
    context.back_path = SCREENS[landing][0]
    context.back_label = dict((key, item_label) for key, _path, item_label in menu).get(landing, SCREENS[landing][1])
    _shell(context, roles, "denied", menu, None, "Not available", None)
    return context


def _shell(context, roles, screen, menu, menu_key, label, reference):
    """The page frame every screen shares: menu, name, role, title."""
    full_name = frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user

    # Frappe creates a session's CSRF token only on demand, and skips the CSRF
    # check while none exists (frappe/auth.py validate_csrf_token). Create it
    # now so the "<!-- csrf_token -->" slot gets a real value and every later
    # POST from this session must carry it.
    frappe.sessions.get_csrf_token()

    context.no_cache = 1
    context.screen = screen
    context.menu_key = menu_key
    context.reference = reference
    context.screen_label = label
    context.menu = menu
    context.full_name = full_name
    context.first_name = full_name.split(" ")[0]
    context.role_label = role_label(roles)
    # Only changes what the page offers; every action is checked again on the server.
    context.can_manage = has_any(roles, SCHEDULE_ROLES)
    context.placeholder_note = PLACEHOLDER_NOTES.get(screen, "")
    context.asset_version = __version__
    # The reference, not the applicant's name, so names stay out of browser history.
    context.title = f"{reference or label} - Sequoia HR"
