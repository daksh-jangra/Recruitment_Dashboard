"""Who may see which HR screen, and which addresses HR accounts may reach.

Pure Python (no Frappe import) so the rules can be unit-tested without a site.
The server enforces these rules in hiring/guard.py (every request) and in
hiring/api.py and www/hiring.py (each screen and data method). Hiding a menu
item is never the only protection.

Role names: the site already has Frappe/ERPNext/HRMS roles called
"HR Manager", "HR User", "Interviewer" and "Auditor", all with Desk access, so
ours use their own names. The screen shows the short labels.
See docs/phase3_checkpoint1_plan.md, section 7.
"""

import re

# Internal role name -> label shown on screen, highest first.
ROLE_LABELS = {
    "Hiring Admin": "HR Admin",
    "Hiring Manager": "HR Manager",
    "Hiring Interviewer": "Interviewer",
    "Hiring Auditor": "Auditor",
}
HIRING_ROLES = tuple(ROLE_LABELS)

ADMIN = "Hiring Admin"
MANAGER = "Hiring Manager"
INTERVIEWER = "Hiring Interviewer"
AUDITOR = "Hiring Auditor"

# Screen key -> (address, menu label)
SCREENS = {
    "home": ("/hiring", "Home"),
    "applications": ("/hiring/applications", "Applications"),
    "interviews": ("/hiring/interviews", "Interviews"),
    "settings": ("/hiring/settings", "Settings"),
    "audit": ("/hiring/audit", "Audit log"),
}

# Which roles may open each screen (and call its data methods).
SCREEN_ACCESS = {
    "home": {ADMIN, MANAGER, AUDITOR},
    "applications": {ADMIN, MANAGER, AUDITOR},
    "interviews": {ADMIN, MANAGER, INTERVIEWER},
    "settings": {ADMIN},
    "audit": {ADMIN, MANAGER, AUDITOR},
}

# Menu per role, in order (approved mockups and plan section 1).
MENUS = {
    ADMIN: ("home", "applications", "interviews", "settings"),
    MANAGER: ("home", "applications", "interviews"),
    INTERVIEWER: ("interviews",),
    AUDITOR: ("home", "applications", "audit"),
}

# Stages (plan section 3), in display order.
STAGES = (
    "New",
    "Under review",
    "Shortlisted",
    "Interview",
    "Selected",
    "Offer sent",
    "Joined",
    "Rejected",
    "On hold",
)

# --- Addresses an HR account may reach -------------------------------------

ALLOWED_EXACT_PATHS = frozenset({
    "/",                 # renders the role's home page (/hiring)
    "/login",
    "/update-password",  # set or reset own password
    "/favicon.ico",
    "/hiring",
})
ALLOWED_PATH_PREFIXES = ("/hiring/", "/assets/")

# Frappe methods HR accounts need for signing in and out and passwords.
ALLOWED_FRAPPE_METHODS = frozenset({
    "login",
    "logout",
    "web_logout",
    "frappe.core.doctype.user.user.update_password",
    "frappe.core.doctype.user.user.reset_password",
    "frappe.core.doctype.user.user.test_password_strength",
})
OWN_METHOD_PREFIX = "recruitment_dashboard.hiring.api."
_METHOD_NAME = re.compile(r"^[a-z_][a-z0-9_.]*$")
_API_METHOD = "/api/method/"


def hiring_roles(roles):
    """The user's HR-screen roles, highest first."""
    roles = set(roles or ())
    return [role for role in HIRING_ROLES if role in roles]


def role_label(roles):
    found = hiring_roles(roles)
    return ROLE_LABELS[found[0]] if found else ""


def can_open(screen, roles):
    return bool(SCREEN_ACCESS.get(screen, set()) & set(roles or ()))


def menu_for(roles):
    """Menu items (key, address, label) for these roles, without repeats."""
    keys = []
    for role in hiring_roles(roles):
        for key in MENUS[role]:
            if key not in keys:
                keys.append(key)
    items = []
    for key in keys:
        path, label = SCREENS[key]
        if key == "interviews" and set(hiring_roles(roles)) == {INTERVIEWER}:
            label = "My interviews"
        items.append((key, path, label))
    return items


def landing_screen(roles):
    """First screen after sign-in: Home, or Interviews for interviewers."""
    return "home" if can_open("home", roles) else "interviews"


def screen_for_path(path):
    """Screen key for an address under /hiring, or None if there is none."""
    path = (path or "").rstrip("/") or "/"
    if path in ("/", "/hiring"):
        return "home"
    for key, (address, _label) in SCREENS.items():
        if path == address:
            return key
    return None


def is_allowed_method(name):
    if not name or not _METHOD_NAME.match(name):
        return False
    return name in ALLOWED_FRAPPE_METHODS or name.startswith(OWN_METHOD_PREFIX)


def is_allowed_request(path, cmd=None):
    """True if an HR account may make this request.

    `cmd` is Frappe's older way to call a method (form value "cmd"), which
    Frappe honours on any address, so it is checked on every request.
    """
    if cmd is not None and cmd != "":
        if not is_allowed_method(str(cmd)):
            return False
    path = path or ""
    if not path.startswith("/") or "//" in path or "\\" in path:
        return False
    if any(part in (".", "..") for part in path.split("/")):
        return False
    if path in ALLOWED_EXACT_PATHS:
        return True
    if path.startswith(_API_METHOD):
        return is_allowed_method(path[len(_API_METHOD):])
    return path.startswith(ALLOWED_PATH_PREFIXES)
