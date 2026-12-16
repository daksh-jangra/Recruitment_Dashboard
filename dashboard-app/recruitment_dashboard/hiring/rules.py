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
ADMIN = "Hiring Admin"
MANAGER = "Hiring Manager"
INTERVIEWER = "Hiring Interviewer"
AUDITOR = "Hiring Auditor"

# Director (2026-12-16): the Boss is shown as "Director" with exactly the HR
# Admin's powers. A Director account has BOTH roles: Hiring Admin gives every
# permission, Hiring Director only changes the label on screen. Hiring
# Director alone gives nothing (it is not counted by hiring_roles), so an
# account missing Hiring Admin stays locked out rather than half working.
DIRECTOR = "Hiring Director"
DIRECTOR_LABEL = "Director"

# Every role this app creates and lists (setup, HR team, audit filter).
HIRING_ROLES = tuple(ROLE_LABELS) + (DIRECTOR,)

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
    # One application: /hiring/applications/<SQF reference> (not a menu item).
    "applicant": {ADMIN, MANAGER, AUDITOR},
    # Its documents and records: /hiring/applications/<reference>/documents.
    # The Auditor sees only the application record there (get_documents).
    "documents": {ADMIN, MANAGER, AUDITOR},
    # Standard CV: /hiring/applications/<reference>/cv (2026-12-07). Same data
    # and same per-role sections as the applicant page (get_applicant).
    "cv": {ADMIN, MANAGER, AUDITOR},
    # The limited candidate page for interview panels: /hiring/interviews/<reference>.
    # An Interviewer sees only their own candidates (checked per candidate).
    "interview_candidate": {ADMIN, MANAGER, INTERVIEWER},
}
# Menu item to highlight on screens that are not menu items.
MENU_PARENT = {"applicant": "applications", "documents": "applications", "cv": "applications",
               "interview_candidate": "interviews"}

# Menu per role, in order (approved mockups and plan section 1).
MENUS = {
    ADMIN: ("home", "applications", "interviews", "audit", "settings"),
    MANAGER: ("home", "applications", "interviews", "audit"),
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
    """The user's HR-screen roles that grant access, highest first
    (Hiring Director is only a label, see DIRECTOR)."""
    roles = set(roles or ())
    return [role for role in ROLE_LABELS if role in roles]


def role_label(roles):
    roles = set(roles or ())
    if DIRECTOR in roles and ADMIN in roles:
        return DIRECTOR_LABEL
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
    prefix = SCREENS["applications"][0] + "/"
    if path.startswith(prefix):
        rest = path[len(prefix):].split("/")
        if len(rest) == 1 and is_reference(rest[0]):
            return "applicant"
        if len(rest) == 2 and is_reference(rest[0]) and rest[1] in ("documents", "cv"):
            return rest[1]
    prefix = SCREENS["interviews"][0] + "/"
    if path.startswith(prefix) and is_reference(path[len(prefix):]):
        return "interview_candidate"
    return None


def reference_from_path(path):
    """The SQF reference in /hiring/applications/<reference>[/documents|/cv]
    or /hiring/interviews/<reference>, or None."""
    screen = screen_for_path(path)
    if screen == "interview_candidate":
        return path.rstrip("/")[len(SCREENS["interviews"][0]) + 1:]
    if screen not in ("applicant", "documents", "cv"):
        return None
    return path.rstrip("/")[len(SCREENS["applications"][0]) + 1:].split("/")[0]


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


# --- Applicant data each role may receive (checkpoint 3) --------------------
#
# The API builds every reply from these sets, so a field a role may not see is
# never sent at all (not just hidden on screen). Plan section 2 and section 7.

# Applicant sections for the HR view (Admin, Manager, Auditor). Interviewers
# get no applicant data until they have interviews (checkpoint 5).
APPLICANT_SECTIONS = {
    ADMIN: frozenset({"candidate", "personal", "qualifications", "experience", "salary",
                      "documents", "declaration", "notes", "history"}),
    MANAGER: frozenset({"candidate", "personal", "qualifications", "experience", "salary",
                        "documents", "declaration", "notes", "history"}),
    AUDITOR: frozenset({"candidate", "qualifications", "experience", "documents",
                        "declaration", "notes", "history"}),
}

# Personal details: never in lists; shown on the applicant page to HR Admin and Manager (recorded).
PERSONAL_FIELDS = ("date_of_birth", "phone_number", "father_husband_name",
                   "address_line1", "address_line2", "city", "state", "pin_code")
REVEAL_ROLES = frozenset({ADMIN, MANAGER})
NOTE_WRITE_ROLES = frozenset({ADMIN, MANAGER})
# Opening a New application moves it to Under review (decision 6).
AUTO_REVIEW_ROLES = frozenset({ADMIN, MANAGER})

# Columns of the Applications list (non-sensitive only).
LIST_COLUMNS = ("reference", "applicant_name", "job_title", "stage", "experience_months",
                "is_fresher", "ctet", "bed", "highest_qualification", "applied_at")
LIST_SORTS = {
    "applied": "applied_at",
    "name": "applicant_name",
    "reference": "reference",
    "job": "job_title",
    "stage": "stage",
    "experience": "experience_months",
}
PAGE_SIZE = 25
MAX_SEARCH_LENGTH = 80
MAX_NOTE_LENGTH = 2000
# Ten or more digits (spaces/dashes allowed): looks like a phone number.
PHONE_LIKE = re.compile(r"(?:\d[\s-]?){10,}")
ACTIVE_STAGES = tuple(s for s in STAGES if s not in ("Joined", "Rejected"))
APPLIED_PERIODS = ("today", "week", "30days")

# Highest qualification shown in the list, best first (plan choice 2).
QUALIFICATION_ORDER = ("post_graduation", "graduation", "class_xii")

_REFERENCE = re.compile(r"^SQF-[0-9]{6}-[0-9A-Z]{6}$")


def applicant_sections(roles):
    """Union of the sections the user's HR roles may see."""
    sections = set()
    for role in hiring_roles(roles):
        sections |= APPLICANT_SECTIONS.get(role, frozenset())
    return frozenset(sections)


def has_any(roles, allowed):
    return bool(set(roles or ()) & allowed)


def is_reference(value):
    return isinstance(value, str) and bool(_REFERENCE.match(value))


def highest_qualification(rows):
    """rows: iterable of (level, qualification). Best of PG, graduation, XII."""
    best = {}
    for level, name in rows:
        if level in QUALIFICATION_ORDER and level not in best and name:
            best[level] = name
    for level in QUALIFICATION_ORDER:
        if level in best:
            return best[level]
    return ""


# "Teaching qualifications" filter on the applications list (2026-12-04). Each
# choice is its own group, with no overlap: CTET only, B.Ed. only, or both.
TEACHING_CHOICES = {"ctet": "CTET", "bed": "B.Ed.", "both": "Both"}


def parse_list_args(args):
    """Validate the Applications list query; raise ValueError on bad input.

    Returns a dict with only known keys and safe values.
    """
    args = args or {}

    def text(key, limit=40):
        value = args.get(key)
        if value is None or value == "":
            return ""
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(key)
        return value.strip()

    stage = text("stage") or "active"
    if stage not in ("active", "all") and stage not in STAGES:
        raise ValueError("stage")
    q = text("q", MAX_SEARCH_LENGTH)
    job = text("job", 140)
    teaching = text("teaching")
    if teaching not in ("",) + tuple(TEACHING_CHOICES):
        raise ValueError("teaching")
    talent = text("talent")
    if talent not in ("", "yes", "no"):
        raise ValueError("talent")
    years = {}
    for key in ("exp_min", "exp_max"):
        value = text(key, 3)
        if value == "":
            years[key] = None
        elif value.isdigit() and int(value) <= 60:
            years[key] = int(value)
        else:
            raise ValueError(key)
    applied = text("applied")
    if applied not in ("",) + APPLIED_PERIODS:
        raise ValueError("applied")
    sort = text("sort") or "applied"
    if sort not in LIST_SORTS:
        raise ValueError("sort")
    order = text("order") or ("desc" if sort in ("applied", "experience") else "asc")
    if order not in ("asc", "desc"):
        raise ValueError("order")
    page = text("page", 5) or "1"
    if not page.isdigit() or not 1 <= int(page) <= 10000:
        raise ValueError("page")
    return {
        "stage": stage, "q": q, "job": job, "teaching": teaching, "talent": talent,
        "exp_min": years["exp_min"], "exp_max": years["exp_max"], "applied": applied,
        "sort": sort, "order": order, "page": int(page),
    }


# Saved filters (checkpoint 6): personal, at most this many per person.
SAVED_FILTER_KEYS = ("stage", "q", "job", "teaching", "talent", "exp_min", "exp_max", "applied", "sort", "order")
MAX_SAVED_FILTERS = 20
MAX_FILTER_LABEL = 60


def upgrade_saved_filter(values):
    """Filters saved before 2026-12-04 had separate CTET and B.Ed. choices
    (yes / no each). Turn the combinations that match a new choice exactly into
    it; drop the rest of the teaching part (for example "CTET: Yes" alone, which
    did not care about B.Ed.)."""
    values = dict(values or {})
    ctet, bed = values.pop("ctet", ""), values.pop("bed", "")
    choice = {("yes", "yes"): "both", ("yes", "no"): "ctet", ("no", "yes"): "bed"}.get((ctet, bed))
    if choice and "teaching" not in values:
        values["teaching"] = choice
    return values


def saved_filter_values(parsed):
    """The parts of a validated list query worth saving (no page, no defaults)."""
    out = {}
    for key in SAVED_FILTER_KEYS:
        value = parsed.get(key)
        if value is None or value == "":
            continue
        if key == "stage" and value == "active":
            continue
        if key == "sort" and value == "applied":
            continue
        if key == "order" and value == ("desc" if parsed.get("sort") in ("applied", "experience") else "asc"):
            continue
        out[key] = str(value)
    return out


def check_filter_label(label):
    """Error text for a saved filter's name, or None."""
    label = (label or "").strip()
    if not label:
        return "Give the filter a name."
    if len(label) > MAX_FILTER_LABEL:
        return f"Please keep the name under {MAX_FILTER_LABEL} characters."
    if PHONE_LIKE.search(label):
        return "Please do not write phone numbers here."
    return None


# Audit log (checkpoint 7): groups of actions the screen can filter by.
AUDIT_KINDS = {
    "sign_in": ("Signed in", "Signed out", "Sign-in failed", "Account locked"),
    "stage": ("Stage changed",),
    "reveal": ("Personal details viewed", "Personal details revealed"),  # "revealed": before 2026-12-09
    "documents": ("Document opened", "Document downloaded", "Application record opened",
                  "Application record created", "Document held by virus scan"),
    "notes": ("Note added",),
    "interviews": ("Interview scheduled", "Interview changed", "Interview cancelled", "Interview restored",
                   "Interview feedback given", "Interview decided", "Interview invitation sent"),
    "emails": ("Email sent", "Email held", "Email withdrawn", "Applied again"),
    "deleted": ("Application deleted",),
}
AUDIT_KIND_LABELS = {
    "sign_in": "Sign-in", "stage": "Stage changes", "reveal": "Personal details viewed",
    "documents": "Documents", "notes": "Notes", "interviews": "Interviews", "emails": "Emails and duplicates",
    "deleted": "Deleted applications",
}
AUDIT_PAGE_SIZE = 50
_REFERENCE = re.compile(r"^SQF-\d{6}-[A-Z0-9]{6}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_audit_args(args):
    """Validate the audit log query; raise ValueError on bad input."""
    args = args or {}

    def text(key, limit=140):
        value = args.get(key)
        if value is None or value == "":
            return ""
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(key)
        return value.strip()

    who = text("who")
    kind = text("kind")
    if kind and kind not in AUDIT_KINDS:
        raise ValueError("kind")
    reference = text("reference", 20).upper()
    if reference and not _REFERENCE.match(reference):
        raise ValueError("reference")
    dates = {}
    for key in ("date_from", "date_to"):
        value = text(key, 10)
        if value and not _ISO_DATE.match(value):
            raise ValueError(key)
        dates[key] = value
    if dates["date_from"] and dates["date_to"] and dates["date_from"] > dates["date_to"]:
        raise ValueError("date_to")
    page = text("page", 5) or "1"
    if not page.isdigit() or not 1 <= int(page) <= 10000:
        raise ValueError("page")
    return {"who": who, "kind": kind, "reference": reference, "date_from": dates["date_from"],
            "date_to": dates["date_to"], "page": int(page)}


# --- Documents and application records (checkpoint 4) -----------------------

# Uploaded documents: HR Admin and Manager (Auditor: no documents, decision 3;
# Interviewer: own candidates' CV and certificates, checkpoint 5).
DOCUMENT_ROLES = frozenset({ADMIN, MANAGER})
# The masked application record PDF: also the Auditor (role matrix).
RECORD_ROLES = frozenset({ADMIN, MANAGER, AUDITOR})
REGENERATE_ROLES = frozenset({ADMIN})

# One proof under each qualification and job (website form of 2026-12-03),
# replacing the mark sheet / degree / B.Ed. / experience letter slots for new
# applications. Field names match the form's slot names (ingest_security.py).
PROOF_QUALIFICATIONS = (
    ("class_x", "class-x", "Class X mark sheet / certificate"),
    ("class_xii", "class-xii", "Class XII / Diploma mark sheet / certificate"),
    ("graduation", "graduation", "Graduation certificate"),
    ("post_graduation", "post-graduation", "Post graduation certificate"),
    ("bed", "bed", "B.Ed. certificate"),
    ("ctet", "ctet", "CTET certificate"),
)
PROOF_SLOTS = (
    tuple((f"proof_{level}", f"proof-{key}", label) for level, key, label in PROOF_QUALIFICATIONS)
    + tuple((f"proof_additional_{n}", f"proof-additional-{n}", f"Additional qualification {n} certificate")
            for n in range(1, 6))
    + tuple((f"proof_experience_{n}", f"proof-job-{n}", f"Proof of job {n}") for n in range(1, 11))
)

# Job Applicant attach field -> (URL slug, label), in display order.
DOCUMENT_SLOTS = (
    ("resume_attachment", "cv", "CV / résumé"),
    ("applicant_photo", "photo", "Photograph"),
    ("doc_marksheet_1", "marksheet-1", "Mark sheets"),
    ("doc_marksheet_2", "marksheet-2", "Mark sheets (file 2)"),
    ("doc_degree_1", "degree-1", "Degree certificate"),
    ("doc_degree_2", "degree-2", "Degree certificate (file 2)"),
    ("doc_bedctet_1", "bedctet-1", "B.Ed. / CTET certificate"),
    ("doc_bedctet_2", "bedctet-2", "B.Ed. / CTET certificate (file 2)"),
    ("doc_experience_1", "experience-1", "Experience letter"),
    ("doc_experience_2", "experience-2", "Experience letter (file 2)"),
) + PROOF_SLOTS + (
    ("declaration_signature", "signature", "Signature"),
)
SLOT_BY_KEY = {key: (field, label) for field, key, label in DOCUMENT_SLOTS}
SLOT_BY_FIELD = {field: (key, label) for field, key, label in DOCUMENT_SLOTS}

# Only these types are ever shown in the browser; anything else is refused.
VIEWABLE_TYPES = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}

# Scan states (Hiring Document.status).
SCAN_PENDING, SCAN_CLEAN, SCAN_QUARANTINED = "Pending", "Clean", "Quarantined"

# Views and downloads per person per window (documents and records together).
DOCUMENT_LIMIT = 100
DOCUMENT_WINDOW_SECONDS = 10 * 60

RECORD_TEMPLATE_VERSION = "record-v1"


def slot_for_key(key):
    """(field, label) for a URL slot key, or None."""
    return SLOT_BY_KEY.get(key) if isinstance(key, str) else None


def file_type(file_url):
    """Lower-case extension of a stored file, if it is a type we show."""
    if not isinstance(file_url, str) or "." not in file_url:
        return None
    ext = file_url.rsplit(".", 1)[1].lower()
    return ext if ext in VIEWABLE_TYPES else None


def download_name(reference, slot_key, file_url):
    """Download name from the reference and slot, never the applicant's own file name."""
    return f"{reference}-{slot_key}.{file_type(file_url) or 'bin'}"


def mask_phone(value):
    """+91 ••••• •••25: last two digits only."""
    digits = [c for c in str(value or "") if c.isdigit()]
    return ("+91 ••••• •••" + "".join(digits[-2:])) if len(digits) >= 2 else "••••"


def can_open_document(roles, slot_key):
    return has_any(roles, DOCUMENT_ROLES) and slot_key in SLOT_BY_KEY


# --- Stages and interviews (checkpoint 5) -------------------------------------
#
# Plan section 3 (stage rules) and the 2026-12-03 decisions: HR = HR Admin;
# the Boss and the admin manager = HR Manager; a separate "interview taker" =
# Interviewer. HR Admin and HR Manager make every move; only HR Admin can undo
# a rejection. The Interviewer and the Auditor never change a stage.

STAGE_ROLES = frozenset({ADMIN, MANAGER})
UNDO_REJECT_ROLES = frozenset({ADMIN})
SCHEDULE_ROLES = frozenset({ADMIN, MANAGER})
DECIDE_ROLES = frozenset({ADMIN, MANAGER})
# Who can sit on an interview panel (HR and the Boss sit in; decision 2026-12-03).
PANEL_ROLES = frozenset({ADMIN, MANAGER, INTERVIEWER})

# Buttons: from stage -> stages it may move to by a button. "Interview" is
# reached only by scheduling the first interview; "back from On hold" and
# "undo rejection" go to the stage the applicant was in before.
STAGE_MOVES = {
    "New": ("Under review", "Rejected", "On hold"),
    "Under review": ("Shortlisted", "Rejected", "On hold"),
    "Shortlisted": ("Rejected", "On hold"),
    "Interview": ("Selected", "Rejected", "On hold"),
    "Selected": ("Offer sent", "Rejected", "On hold"),
    "Offer sent": ("Joined", "Rejected", "On hold"),
    "On hold": ("Rejected",),
    "Rejected": (),
    "Joined": (),
}
# Stages "On hold" may return to, and a rejection may be undone to.
RETURNABLE_STAGES = ("New", "Under review", "Shortlisted", "Interview", "Selected", "Offer sent")
# Stages from which an interview may be scheduled.
SCHEDULABLE_STAGES = ("Shortlisted", "Interview")
# Stages in which an applicant's open interviews are still live: they get
# reminders, feedback and a decision (review 2026-12-04: "On hold" keeps them
# open and decidable). In any other stage an open interview is shown as
# closed and is not counted, reminded or decided.
INTERVIEW_STAGES = ("Interview", "On hold")

# HRMS's own Job Applicant status kept in step with our stage (plan section 3).
HRMS_STATUS = {
    "New": "Open", "Under review": "Open", "Shortlisted": "Open", "Interview": "Open",
    "Selected": "Open", "Offer sent": "Open", "On hold": "Hold", "Rejected": "Rejected",
    "Joined": "Accepted",
}

# Rejection reasons (mockup list, decision 7). HR only; never sent to the applicant.
REJECT_REASONS = (
    "Does not meet the qualification needed",
    "Not enough relevant experience",
    "Salary expectation too high",
    "Position filled",
    "Did not attend the interview",
    "Did not clear the interview",
    "Offer declined",
    "Other",
)
REASON_DETAILS_REQUIRED = frozenset({"Other"})
MAX_REASON_DETAILS = 500
MAX_HOLD_NOTE = 500

# Interview rounds and the skills rated 1-5 in each (decision 2026-12-03).
ROUNDS = {
    "Demo class": ("Subject knowledge", "Teaching", "Communication"),
    "Panel": ("Subject knowledge", "Attitude", "Communication"),
    "Technical": ("Technical skill", "Problem solving", "Communication"),
    "Skill trial": ("Skill level", "Fitness", "Communication"),
}
# Rounds offered per job category (careers-site category key).
ROUNDS_BY_CATEGORY = {
    "academic": ("Demo class", "Panel"),
    "sports": ("Skill trial", "Panel"),
    "technology": ("Technical", "Panel"),
    "operations": ("Panel",),
}
INTERVIEW_MODES = ("In person", "Video call", "Phone")
MAX_PANEL = 6
MAX_PLACE_LENGTH = 200
MAX_FEEDBACK_LENGTH = 2000
# The interview taker keeps access to a candidate this long after their last
# interview with them (decision 2026-12-03); the page says when it ends.
INTERVIEWER_ACCESS_DAYS = 30
# Documents an Interviewer may open: CV and qualification certificates (decision 4).
INTERVIEWER_SLOTS = frozenset(
    {"cv", "marksheet-1", "marksheet-2", "degree-1", "degree-2", "bedctet-1", "bedctet-2"}
    # Qualification proofs too, except Class X (its row is hidden from them as well);
    # not the proofs of work, like the experience letters before.
    | {key for field, key, _label in PROOF_SLOTS if field.startswith("proof_") and "experience" not in field
       and field != "proof_class_x"}
)
# Qualification levels hidden from Interviewers (decision 4: no Class X row).
INTERVIEWER_HIDDEN_LEVELS = frozenset({"class_x"})
# Reminder choices on the schedule form.
REMINDERS = {"day": 24 * 60, "hour": 60}  # minutes before the start


def allowed_moves(stage, roles):
    """Stages this user may move an applicant to from `stage` with a button."""
    if not has_any(roles, STAGE_ROLES):
        return ()
    return STAGE_MOVES.get(stage or "New", ())


def rounds_for_category(category):
    """Rounds HR may pick for a job category; Panel for anything unknown."""
    return ROUNDS_BY_CATEGORY.get(category, ("Panel",))


def check_reason(reason, details):
    """Error text for a rejection reason, or None if it is acceptable."""
    if reason not in REJECT_REASONS:
        return "Choose a reason."
    details = (details or "").strip()
    if reason in REASON_DETAILS_REQUIRED and not details:
        return "Please explain the reason."
    if len(details) > MAX_REASON_DETAILS:
        return f"Please keep the details under {MAX_REASON_DETAILS} characters."
    if PHONE_LIKE.search(details):
        return "Please do not write phone numbers here."
    return None


def check_rating(value):
    """A 1-5 whole-number rating, or None."""
    try:
        number = int(str(value))
    except (TypeError, ValueError):
        return None
    return number if 1 <= number <= 5 and str(value).strip() == str(number) else None


# --- Clearing out old applications (checkpoint 8) ------------------------------
# Agreed 2026-12-03; easy to change. See hiring/retention.py.
KEEP_REJECTED_MONTHS = 12     # after the rejection
KEEP_TALENT_POOL_MONTHS = 24  # after the rejection, if the applicant agreed to the talent pool
LIST_UNDECIDED_MONTHS = 12    # undecided this long: listed for HR Admin, never deleted automatically
KEEP_RULE_TEXT = {
    "rejected": f"Automatic: rejected over {KEEP_REJECTED_MONTHS} months ago",
    "talent": f"Automatic: talent pool, rejected over {KEEP_TALENT_POOL_MONTHS} months ago",
}
# Reasons HR Admin can give when deleting on request (no free text: no personal data).
DELETE_REASONS = {"asked": "Applicant asked", "other": "Other"}
