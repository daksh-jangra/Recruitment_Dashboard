"""Configure the local HR site after `bench new-site` (fake data only).

Run by ../setup-site.sh inside the backend container, with the site name,
ingest user and positions passed as environment variables. Safe to re-run:
every step checks what already exists.

Steps:
  1. Complete the ERPNext setup wizard with a fake company (official
     frappe.desk.page.setup_wizard.setup_wizard.setup_complete).
  2. Switch off HRMS's public "job_application" web form, so applications
     can only arrive through the signed ingest endpoint.
  3. Create the "Recruitment Ingest" role (no Desk access) with only
     create + owner-only write on Job Applicant (docs/ingest_api.md).
  4. Create the ingest service user: Website User, that one role, no
     password, no API keys, no welcome email.
  5. Create departments, designations and one Job Opening per plugin post,
     named by the plugin's post ID (Document.insert(set_name=...)).
  6. HR screen (phase 3): create the four HR roles (no Desk access), name the
     site "Sequoia HR" on the sign-in page, switch off self sign-up, and
     create fake test users: one per HR role plus one with no role. Their
     shared password is HIRING_TEST_PASSWORD from the gitignored .env.
"""

import json
import os
import sys

import frappe

SITE = os.environ["FRAPPE_SITE_NAME"]
INGEST_USER = os.environ["RECRUITMENT_INGEST_USER"]
HIRING_TEST_PASSWORD = os.environ.get("HIRING_TEST_PASSWORD", "")
POSITIONS = json.loads(os.environ["SQF_POSITIONS_JSON"])

COMPANY = "Sequoia Fitness (LOCAL)"
ABBR = "SQFL"
ROLE = "Recruitment Ingest"
DEPARTMENTS = {
    "academic": "Academic",
    "sports": "Sports",
    "operations": "Operations",
    "technology": "Technology",
}


def say(message):
    print(message, flush=True)


def complete_setup_wizard():
    if frappe.is_setup_complete():
        say("setup wizard: already complete")
        return
    from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

    result = setup_complete(
        {
            "language": "English",
            "country": "India",
            "timezone": "Asia/Kolkata",
            "currency": "INR",
            "company_name": COMPANY,
            "company_abbr": ABBR,
            "chart_of_accounts": "Standard",
            "fy_start_date": "2026-04-01",
            "fy_end_date": "2027-03-31",
            "setup_demo": 0,
            "enable_telemetry": 0,
            "allow_recording_first_session": 0,
        }
    )
    frappe.db.commit()
    if not frappe.is_setup_complete():
        raise SystemExit(f"setup wizard did not complete: {result}")
    say("setup wizard: completed with fake company")


def disable_public_job_application_form():
    name = "job-application"
    if not frappe.db.exists("Web Form", name):
        name = frappe.db.get_value("Web Form", {"route": "job_application"})
    if not name:
        say("public job application web form: not present")
        return
    if frappe.db.get_value("Web Form", name, "published"):
        frappe.db.set_value("Web Form", name, "published", 0)
        say("public job application web form: switched off")
    else:
        say("public job application web form: already off")


def ensure_role():
    if not frappe.db.exists("Role", ROLE):
        frappe.get_doc(
            {"doctype": "Role", "role_name": ROLE, "desk_access": 0}
        ).insert()
        say(f"role {ROLE}: created")
    else:
        frappe.db.set_value("Role", ROLE, "desk_access", 0)

    from frappe.permissions import setup_custom_perms

    setup_custom_perms("Job Applicant")
    rows = frappe.get_all(
        "Custom DocPerm",
        filters={"parent": "Job Applicant", "role": ROLE},
        pluck="name",
    )
    wanted = {
        "permlevel": 0,
        "if_owner": 1,
        "create": 1,
        "write": 1,
    }
    rights = (
        "read", "select", "delete", "submit", "cancel", "amend", "report",
        "import", "export", "print", "email", "share",
    )
    if len(rows) == 1:
        perm = frappe.get_doc("Custom DocPerm", rows[0])
    else:
        for row in rows:
            frappe.delete_doc("Custom DocPerm", row, ignore_permissions=True)
        perm = frappe.get_doc(
            {
                "doctype": "Custom DocPerm",
                "parent": "Job Applicant",
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": ROLE,
            }
        )
    perm.update(wanted)
    for right in rights:
        perm.set(right, 0)
    perm.save() if not perm.is_new() else perm.insert()
    frappe.clear_cache(doctype="Job Applicant")
    say(f"role {ROLE}: Job Applicant create + owner-only write, nothing else")


def ensure_ingest_user():
    if INGEST_USER in {"Administrator", "Guest"}:
        raise SystemExit("RECRUITMENT_INGEST_USER must be a dedicated account")
    if frappe.db.exists("User", INGEST_USER):
        user = frappe.get_doc("User", INGEST_USER)
    else:
        user = frappe.new_doc("User")
        user.email = INGEST_USER
        user.first_name = "WordPress ingest (service)"
        user.send_welcome_email = 0
    user.enabled = 1
    user.set("roles", [{"role": ROLE}])
    user.flags.no_welcome_mail = True
    user.save() if not user.is_new() else user.insert()
    user.reload()
    roles = {row.role for row in user.roles}
    if user.user_type != "Website User" or roles != {ROLE} or user.api_key:
        raise SystemExit("ingest user is not least-privileged after setup")
    say(f"ingest user: Website User with only {ROLE}, no password, no API key")


def ensure_job_openings():
    company = frappe.db.get_value("Company", {"company_name": COMPANY}, "name")
    if not company:
        raise SystemExit("fake company missing; setup wizard did not run")

    departments = {}
    for key, label in DEPARTMENTS.items():
        name = frappe.db.get_value(
            "Department", {"department_name": label, "company": company}
        )
        if not name:
            name = frappe.get_doc(
                {"doctype": "Department", "department_name": label, "company": company}
            ).insert().name
        departments[key] = name

    created = 0
    retitled = 0
    for post in POSITIONS:
        title = post["title"]
        if not frappe.db.exists("Designation", title):
            frappe.get_doc(
                {"doctype": "Designation", "designation_name": title}
            ).insert()
        if frappe.db.exists("Job Opening", post["post_id"]):
            # Keep the title in step with the plugin's list when it changes.
            opening = frappe.get_doc("Job Opening", post["post_id"])
            if opening.job_title != title or opening.designation != title:
                opening.job_title = title
                opening.designation = title
                opening.save()
                retitled += 1
            continue
        frappe.get_doc(
            {
                "doctype": "Job Opening",
                "job_title": title,
                "designation": title,
                "company": company,
                "department": departments[post["category"]],
                "status": "Open" if post["open"] else "Closed",
                # Never list openings on Frappe's own /jobs page; applicants
                # use the WordPress Careers page.
                "publish": 0,
                "description": (
                    f"<p>Post ID: {post['post_id']}<br>"
                    f"Category: {DEPARTMENTS[post['category']]}<br>"
                    "Source: WordPress application form (fake local data).</p>"
                ),
            }
        ).insert(set_name=post["post_id"])
        created += 1

    total = frappe.db.count("Job Opening", {"name": ["in", [p["post_id"] for p in POSITIONS]]})
    say(f"job openings: {created} created, {retitled} retitled, {total} of {len(POSITIONS)} present")
    if total != len(POSITIONS):
        raise SystemExit("some Job Openings are missing")


# Fake HR test accounts: (email, first name, last name, role or None).
HR_TEST_USERS = (
    ("hr.admin@example.test", "Anil", "Gupta (fake)", "Hiring Admin"),
    ("hr.manager@example.test", "Priya", "Sharma (fake)", "Hiring Manager"),
    ("hr.interviewer@example.test", "Rahul", "Bose (fake)", "Hiring Interviewer"),
    ("hr.auditor@example.test", "Kavita", "Rao (fake)", "Hiring Auditor"),
    ("no.role@example.test", "Website", "User (fake)", None),
)


def ensure_hiring_screen():
    from recruitment_dashboard.hiring.setup import ensure_roles

    ensure_roles()
    say("HR roles: Hiring Admin, Hiring Manager, Hiring Interviewer, Hiring Auditor (no Desk access)")

    settings = frappe.get_doc("Website Settings")
    settings.app_name = "Sequoia HR"
    settings.disable_signup = 1
    settings.save()
    say("sign-in page: named Sequoia HR, self sign-up off")


def ensure_hr_test_users():
    if len(HIRING_TEST_PASSWORD) < 16:
        raise SystemExit("HIRING_TEST_PASSWORD missing or too short in .env (run init-env.sh)")
    from frappe.utils.password import update_password

    for email, first, last, role in HR_TEST_USERS:
        if frappe.db.exists("User", email):
            user = frappe.get_doc("User", email)
        else:
            user = frappe.new_doc("User")
            user.email = email
            user.send_welcome_email = 0
        user.first_name = first
        user.last_name = last
        user.enabled = 1
        user.set("roles", [{"role": role}] if role else [])
        user.flags.no_welcome_mail = True
        user.save() if not user.is_new() else user.insert()
        update_password(email, HIRING_TEST_PASSWORD, logout_all_sessions=False)
        user.reload()
        if user.user_type != "Website User":
            raise SystemExit(f"{email} is not a Website User after setup")
    say(f"HR test users: {len(HR_TEST_USERS)} fake accounts (Website Users), password from .env")


def main():
    os.chdir("/home/frappe/frappe-bench/sites")
    frappe.init(site=SITE, sites_path=".")
    frappe.connect()
    try:
        complete_setup_wizard()
        disable_public_job_application_form()
        ensure_role()
        ensure_ingest_user()
        ensure_job_openings()
        ensure_hiring_screen()
        ensure_hr_test_users()
        frappe.db.commit()
    except BaseException:
        frappe.db.rollback()
        raise
    finally:
        frappe.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
