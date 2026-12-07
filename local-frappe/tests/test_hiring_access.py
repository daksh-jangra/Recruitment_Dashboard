#!/usr/bin/env python3
"""Permission tests for the HR screen (/hiring) on the LOCAL stack.

Signs in over HTTP as each fake HR test account and checks, through the
server and not the screen:
  - each role sees only its own menu and screens;
  - every other address (Desk, /me, print view, Frappe's generic data APIs,
    private files, other methods, the older "cmd" calls) is refused;
  - the Home data method is refused to roles without Home, and its counts
    match the database, with no personal details in the reply;
  - signed-out visitors are sent to the sign-in page;
  - the Administrator account still reaches Desk, and is the only enabled
    back-office (System User) account.

Every test states the REQUIRED behaviour; a FAIL is a defect to fix.
Fake data only.

Needs: the stack running and local-frappe/setup-site.sh completed (it creates
the test accounts; their password is HIRING_TEST_PASSWORD in local-frappe/.env).
Usage (from the project root):  python3 local-frappe/tests/test_hiring_access.py
Exit code 0 = every test passed.
"""

import http.cookiejar
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
STACK = HERE.parent
ROOT = STACK.parent


def load_env():
    env = {}
    for line in (STACK / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


ENV = load_env()
BASE = f"http://127.0.0.1:{ENV['FRAPPE_HTTP_PORT']}"
SITE = ENV["FRAPPE_SITE_NAME"]
PASSWORD = ENV.get("HIRING_TEST_PASSWORD", "")
API = "/api/method/recruitment_dashboard.hiring.api."

ACCOUNTS = {
    "Hiring Admin": "hr.admin@example.test",
    "Hiring Manager": "hr.manager@example.test",
    "Hiring Interviewer": "hr.interviewer@example.test",
    "Hiring Auditor": "hr.auditor@example.test",
}
NO_ROLE = "no.role@example.test"

EXPECTED_MENU = {
    "Hiring Admin": ["Home", "Applications", "Interviews", "Audit log", "Settings"],
    "Hiring Manager": ["Home", "Applications", "Interviews", "Audit log"],
    "Hiring Interviewer": ["My interviews"],
    "Hiring Auditor": ["Home", "Applications", "Audit log"],
}
EXPECTED_LABEL = {
    "Hiring Admin": "HR Admin", "Hiring Manager": "HR Manager",
    "Hiring Interviewer": "Interviewer", "Hiring Auditor": "Auditor",
}
SCREENS = {
    "/hiring/applications": {"Hiring Admin", "Hiring Manager", "Hiring Auditor"},
    "/hiring/interviews": {"Hiring Admin", "Hiring Manager", "Hiring Interviewer"},
    "/hiring/settings": {"Hiring Admin"},
    "/hiring/audit": {"Hiring Admin", "Hiring Manager", "Hiring Auditor"},
}
HOME_ROLES = {"Hiring Admin", "Hiring Manager", "Hiring Auditor"}
HOME_PATH = {role: ("/hiring" if role in HOME_ROLES else "/hiring/interviews") for role in EXPECTED_MENU}

results = []


def record(name, passed, detail=""):
    results.append((name, passed))
    print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""), flush=True)


# --- HTTP ------------------------------------------------------------------------

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Browser:
    """One signed-in (or signed-out) visitor with its own cookies."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), NoRedirect()
        )
        self.csrf = ""

    def request(self, path, data=None, method=None, headers=None, accept="application/json"):
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data).encode()
        hdrs = {"Accept": accept}
        if body is not None:
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        hdrs.update(headers or {})
        req = urllib.request.Request(BASE + path, data=body, headers=hdrs, method=method or ("POST" if body else "GET"))
        try:
            with self.opener.open(req, timeout=60) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()

    def page(self, path):
        return self.request(path, accept="text/html")

    def login(self, user, password, code=True):
        """Password, then the emailed code (checkpoint 7, see signin.py)."""
        from signin import sign_in  # noqa: PLC0415

        def post(data):
            status, _h, body = self.request("/api/method/login", data=data)
            return status, body
        return sign_in(post, user, password, code=code)


def nav_labels(html):
    nav = re.search(r'<ul class="nav">(.*?)</ul>', html, re.S)
    if not nav:
        return []
    labels = []
    for item in re.findall(r"<a [^>]*>(.*?)</a>", nav.group(1), re.S):
        text = re.sub(r"<svg.*?</svg>", "", item, flags=re.S)
        text = re.sub(r"<span.*?</span>", "", text, flags=re.S)
        labels.append(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text)).strip())
    return labels


# --- in-site helper (runs inside the backend container as Administrator) ---------

def site(code, **params):
    script = (
        "import json, os, frappe\n"
        "os.chdir('/home/frappe/frappe-bench/sites')\n"
        f"frappe.init(site={SITE!r}, sites_path='.')\n"
        "frappe.connect()\n"
        f"P = json.loads({json.dumps(json.dumps(params))})\n"
        "result = None\n"
        "try:\n"
        + "".join("    " + line + "\n" for line in code.strip().splitlines())
        + "finally:\n"
        "    frappe.destroy()\n"
        "print('@@RESULT@@' + json.dumps(result, default=str))\n"
    )
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "env/bin/python", "-"],
        cwd=STACK, input=script.encode(), capture_output=True, check=False,
    )
    for line in reversed(out.stdout.decode().splitlines()):
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    raise RuntimeError("site helper failed: " + out.stderr.decode()[-800:])


# --- tests -----------------------------------------------------------------------

def test_setup():
    print("\n## Roles and test accounts")
    data = site("""
roles = {}
for name in ('Hiring Admin', 'Hiring Manager', 'Hiring Interviewer', 'Hiring Auditor'):
    roles[name] = frappe.db.get_value('Role', name, ['desk_access', 'home_page', 'disabled'], as_dict=True)
perms = frappe.db.sql('''select parent, role from `tabCustom DocPerm` where role like 'Hiring %%'
                         union all
                         select parent, role from `tabDocPerm` where role like 'Hiring %%' ''')
users = {}
for email in P['emails']:
    u = frappe.db.get_value('User', email, ['user_type', 'enabled'], as_dict=True)
    users[email] = {'user': u, 'roles': sorted(frappe.get_roles(email))}
desk = frappe.get_all('User', filters={'user_type': 'System User', 'enabled': 1,
                                      'name': ['not in', ['Administrator', 'Guest']]}, pluck='name')
result = {'roles': roles, 'perms': perms, 'users': users, 'desk': desk,
          'no_stage': frappe.db.count('Job Applicant', {'hr_stage': ['in', ['', None]]})}
""", emails=list(ACCOUNTS.values()) + [NO_ROLE])
    # Hardening review 2026-12-07: only Administrator may reach the back office.
    record("no enabled back-office (System User) account other than Administrator",
           data["desk"] == [], f"{len(data['desk'])} found")
    for name, role in data["roles"].items():
        record(f"role {name} exists with no Desk access and home page /hiring",
               bool(role) and role["desk_access"] == 0 and role["home_page"] == "hiring" and not role["disabled"],
               str(role))
    record("HR roles have no document permissions on any DocType (generic APIs must refuse them)",
           data["perms"] == [], str(data["perms"])[:200])
    for role, email in ACCOUNTS.items():
        info = data["users"][email]
        own = [r for r in info["roles"] if r not in ("All", "Guest")]
        record(f"{email} is an enabled Website User with only {role}",
               info["user"] and info["user"]["user_type"] == "Website User" and info["user"]["enabled"] == 1
               and own == [role], str(info))
    info = data["users"][NO_ROLE]
    record(f"{NO_ROLE} is a Website User with no HR role",
           info["user"]["user_type"] == "Website User"
           and not [r for r in info["roles"] if r.startswith("Hiring")], str(info["roles"]))
    record("every applicant has a stage (existing ones were set to New)", data["no_stage"] == 0, str(data["no_stage"]))


def test_guest():
    print("\n## Signed-out visitor")
    guest = Browser()
    status, headers, _ = guest.page("/hiring")
    location = headers.get("Location", "")
    record("/hiring sends a signed-out visitor to the sign-in page",
           status in (301, 302) and "/login?redirect-to=%2Fhiring" in location, f"{status} {location}")
    status, headers, _ = guest.page("/hiring/applications")
    location = headers.get("Location", "")
    record("/hiring/applications returns there after sign-in",
           status in (301, 302) and "redirect-to=%2Fhiring%2Fapplications" in location, f"{status} {location}")
    status, _h, _b = guest.request(API + "get_home")
    record("Home data method refuses a signed-out visitor", status == 403, str(status))
    status, _h, body = guest.page("/login")
    html = body.decode("utf-8", "replace")
    record("sign-in page is Frappe's own, says \"Login to Sequoia Dashboard\" and is restyled",
           status == 200 and "Login to Sequoia Dashboard" in html
           and "/assets/recruitment_dashboard/hiring/login.css?v=" in html,
           str(status))
    logo = "/assets/recruitment_dashboard/hiring/sequoia-logo.png"
    record("sign-in page shows the Sequoia logo, not ERPNext's (page, after-sign-in splash, tab icon)",
           f'class="app-logo" src="{logo}"' in html and f'<img src="{logo}"' in html
           and f'href="{logo}"' in html and "/assets/erpnext/images/" not in html)
    status, _h, body = guest.request(logo, accept="*/*")
    record("the Sequoia logo is served and matches the app file",
           status == 200 and body == (ROOT / "dashboard-app/recruitment_dashboard/public/hiring/sequoia-logo.png").read_bytes(),
           str(status))
    status, _h, body = guest.request("/assets/recruitment_dashboard/hiring/login.css", accept="*/*")
    css = body.decode("utf-8", "replace")
    record("the sign-in page's top bar (Home link and empty menu button) is hidden",
           status == 200 and 'body[data-path="login"] nav.navbar {\n  display: none;' in css, str(status))
    for asset, local in (("hr.css", ROOT / "dashboard-app/recruitment_dashboard/public/hiring/hr.css"),
                         ("hiring.js", ROOT / "dashboard-app/recruitment_dashboard/public/hiring/hiring.js")):
        status, _h, body = guest.request(f"/assets/recruitment_dashboard/hiring/{asset}", accept="*/*")
        record(f"/assets/recruitment_dashboard/hiring/{asset} is served and matches the app file",
               status == 200 and body == local.read_bytes(), str(status))


def blocked_requests(private_file):
    """(description, method, path, data) that every HR account must be refused."""
    reqs = [
        ("Desk", "GET", "/app", None),
        ("Desk: Job Applicant list", "GET", "/app/job-applicant", None),
        ("Desk: legacy /desk", "GET", "/desk", None),
        ("portal page /me", "GET", "/me", None),
        ("print view of an applicant", "GET", "/printview?doctype=Job%20Applicant&name=x", None),
        ("website list page", "GET", "/list/job-applicant", None),
        ("HRMS roster at /hr", "GET", "/hr/roster", None),
        ("REST: Job Applicant list", "GET", "/api/resource/Job%20Applicant", None),
        ("REST: User list", "GET", "/api/resource/User", None),
        ("REST v2 document", "GET", "/api/v2/document/Job%20Applicant/x", None),
        ("REST v1 path to our own method", "GET", "/api/v1/method/recruitment_dashboard.hiring.api.get_home", None),
        ("frappe.client.get_list", "GET", "/api/method/frappe.client.get_list?doctype=Job%20Applicant", None),
        ("frappe.client.get_value", "GET", "/api/method/frappe.client.get_value?doctype=User&fieldname=name", None),
        ("report view", "POST", "/api/method/frappe.desk.reportview.get", {"doctype": "Job Applicant"}),
        ("form load (getdoc)", "GET", "/api/method/frappe.desk.form.load.getdoc?doctype=Job%20Applicant&name=x", None),
        ("link search", "GET", "/api/method/frappe.desk.search.search_link?doctype=Job%20Applicant&txt=a", None),
        ("upload_file", "POST", "/api/method/upload_file", {"x": "1"}),
        ("ingest endpoint", "POST", "/api/method/recruitment_dashboard.api.ingest", {"x": "1"}),
        ("older cmd call on /", "POST", "/", {"cmd": "frappe.client.get_list", "doctype": "Job Applicant"}),
        ("older cmd call on /hiring", "GET", "/hiring?cmd=frappe.client.get_list&doctype=Job%20Applicant", None),
        ("backups folder", "GET", "/backups/x.sql.gz", None),
    ]
    if private_file:
        reqs.append(("a real private applicant file", "GET", private_file, None))
    return reqs


def test_roles(private_file, db_counts):
    for role, email in ACCOUNTS.items():
        label = EXPECTED_LABEL[role]
        print(f"\n## {label} ({role}, {email})")
        b = Browser()
        status, reply = b.login(email, PASSWORD)
        record(f"{label}: signs in with Frappe's login and lands on /hiring",
               status == 200 and reply.get("home_page") == "/hiring", f"{status} {reply.get('home_page')}")

        # Home or redirect
        status, headers, body = b.page("/hiring")
        if role in HOME_ROLES:
            html = body.decode("utf-8", "replace")
            record(f"{label}: /hiring opens Home", status == 200 and 'data-screen="home"' in html, str(status))
            menu_html = html
        else:
            record(f"{label}: /hiring sends them to their interviews (no Home)",
                   status in (301, 302) and headers.get("Location", "").endswith("/hiring/interviews"),
                   f"{status} {headers.get('Location')}")
            status, _h, body = b.page("/hiring/interviews")
            menu_html = body.decode("utf-8", "replace")
        record(f"{label}: menu is exactly {EXPECTED_MENU[role]}",
               nav_labels(menu_html) == EXPECTED_MENU[role], str(nav_labels(menu_html)))
        record(f"{label}: page shows the role label and a CSRF token",
               f">{label}<" in menu_html and re.search(r'frappe\.csrf_token = "[0-9a-f]+"', menu_html) is not None)
        record(f"{label}: page has no link to Desk",
               re.search(r"""["']/(app|desk)(["'/?#])""", menu_html) is None)
        token = re.search(r'frappe\.csrf_token = "([0-9a-f]+)"', menu_html)
        b.csrf = token.group(1) if token else ""
        # With a token in the session, Frappe refuses any POST that lacks it.
        status, _h, _b = b.request("/api/method/logout", data={"x": "1"},
                                   headers={"X-Frappe-CSRF-Token": "wrong"})
        status2, _h, _b = b.page(HOME_PATH[role])
        record(f"{label}: POST with a wrong CSRF token is refused (still signed in)",
               status == 400 and status2 == 200, f"{status} {status2}")

        # Screens
        for path, allowed in SCREENS.items():
            status, _h, _b = b.page(path)
            want = 200 if role in allowed else 403
            record(f"{label}: {path} -> {want}", status == want, str(status))
        status, _h, _b = b.page("/hiring/does-not-exist")
        record(f"{label}: unknown /hiring address -> 404", status == 404, str(status))

        # Home data method
        status, _h, body = b.request(API + "get_home")
        if role in HOME_ROLES:
            data = json.loads(body).get("message", {}) if status == 200 else {}
            record(f"{label}: Home data method allowed", status == 200, str(status))
            ok = (data.get("stages") == db_counts["stages"] and data.get("total") == db_counts["total"]
                  and sum(r["total"] for r in data.get("by_role", [])) == db_counts["total"]
                  and data.get("details", {}).get("new_this_week") == db_counts["new_this_week"])
            record(f"{label}: Home counts match the database", ok,
                   f"api={data.get('stages')} total={data.get('total')} db={db_counts}")
            text = body.decode("utf-8", "replace")
            leaked = [v for v in db_counts["pii_samples"] if v and v in text]
            keys = [k for k in ("date_of_birth", "phone_number", "email_id", "address_line1", "father_husband_name", "pin_code") if k in text]
            record(f"{label}: Home reply contains no personal details or emails", not leaked and not keys,
                   f"values={len(leaked)} keys={keys}")
        else:
            record(f"{label}: Home data method refused (403)", status == 403, str(status))
        status, _h, _b = b.request(API + "get_home", data={"x": "1"},
                                   headers={"X-Frappe-CSRF-Token": "wrong"})
        record(f"{label}: Home data method refuses POST (read-only, GET only)", status in (400, 403, 405), str(status))

        # Everything else is blocked. POSTs carry the session's real CSRF token,
        # so it is our guard (403) that refuses them, not the CSRF check (400).
        for desc, method, path, data in blocked_requests(private_file):
            status, _h, body = b.request(path, data=data, method=method,
                                         headers={"X-Frappe-CSRF-Token": b.csrf},
                                         accept="application/json" if path.startswith("/api") else "text/html")
            record(f"{label}: blocked - {desc}", status == 403, f"{status}")

        # Sign out
        status, _h, _b = b.request("/api/method/web_logout", accept="text/html")
        status2, headers, _ = b.page("/hiring")
        record(f"{label}: sign out ends the session", status == 200 and status2 in (301, 302), f"{status} {status2}")


def test_no_role_user():
    print("\n## Signed-in website user with no HR role")
    b = Browser()
    status, _reply = b.login(NO_ROLE, PASSWORD)
    record("no-role user signs in", status == 200, str(status))
    for path in ("/hiring", "/hiring/applications", "/hiring/settings"):
        status, _h, _b = b.page(path)
        record(f"no-role user: {path} -> 403", status == 403, str(status))
    status, _h, _b = b.request(API + "get_home")
    record("no-role user: Home data method refused", status == 403, str(status))
    status, _h, _b = b.page("/app")
    record("no-role user: Desk refused by Frappe (Website User)", status == 403, str(status))
    status, _h, _b = b.request("/api/resource/Job%20Applicant")
    record("no-role user: REST Job Applicant list refused", status == 403, str(status))


def test_administrator(private_file):
    print("\n## Administrator (setup and emergencies)")
    b = Browser()
    status, _reply = b.login("Administrator", ENV["FRAPPE_ADMIN_PASSWORD"])
    record("Administrator signs in", status == 200, str(status))
    status, _h, _b = b.page("/app")
    record("Administrator still reaches Desk", status == 200, str(status))
    if private_file:
        status, _h, _b = b.request(private_file, accept="*/*")
        record("the private file used above exists (Administrator can open it)", status == 200, str(status))


def main():
    if len(PASSWORD) < 16:
        print("HIRING_TEST_PASSWORD missing in local-frappe/.env: run init-env.sh and setup-site.sh")
        return 1
    try:
        test_setup()
    except Exception as exc:
        record("setup checks ran", False, repr(exc)[:300])

    db = site("""
from datetime import timedelta
from frappe.utils import getdate, now_datetime
today = getdate(now_datetime())
week_start = today - timedelta(days=today.weekday())
stages = dict.fromkeys(P['stages'], 0)
# Only applications from the form (SQF reference) are counted on the HR screen.
for stage, n in frappe.db.sql("select coalesce(nullif(hr_stage,''),'New'), count(*) from `tabJob Applicant` where reference_number like 'SQF-%%' group by 1", ()):
    stages[stage] = stages.get(stage, 0) + int(n)
new = frappe.db.sql("select count(*) from `tabJob Applicant` where reference_number like 'SQF-%%' and date(coalesce(received_at, creation)) >= %s", week_start)[0][0]
samples = []
for row in frappe.get_all('Job Applicant', fields=['email_id', 'phone_number', 'father_husband_name', 'address_line1'], limit=25):
    samples += [v for v in row.values() if v and len(str(v)) > 5]
f = frappe.db.sql("select file_url from `tabFile` where is_private=1 and attached_to_doctype='Job Applicant' limit 1")
result = {'stages': stages, 'total': sum(stages.values()), 'new_this_week': int(new),
          'pii_samples': [str(s) for s in samples], 'private_file': f[0][0] if f else None}
""", stages=["New", "Under review", "Shortlisted", "Interview", "Selected", "Offer sent", "Joined", "Rejected", "On hold"])
    private_file = db.pop("private_file")
    record("a private applicant file exists to test direct access", bool(private_file))

    for test in (test_guest, lambda: test_roles(private_file, db), test_no_role_user,
                 lambda: test_administrator(private_file)):
        try:
            test()
        except Exception as exc:  # report and continue with the next group
            record(f"{getattr(test, '__name__', 'test')} ran to completion", False, repr(exc)[:300])
    failed = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
