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
  6. HR screen (phase 3): create the four HR roles (no Desk access), switch off
     self sign-up (the sign-in page's name and logo are set by the app's
     after_migrate, hiring/setup.py ensure_sign_in_page), and
     create fake test users: one per HR role plus one with no role. Their
     shared password is HIRING_TEST_PASSWORD from the gitignored .env.
  7. Fake applications for the HR screen (phase 3, checkpoint 3): 60 varied
     applicants (several job roles, every stage, CTET and B.Ed. yes and no,
     some freshers) on seed.NN@example.test addresses, so the list, filters
     and permission tests have realistic data. Created once; never changed.
"""

import json
import os
import random
import sys
from datetime import timedelta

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
    settings.disable_signup = 1
    settings.save()
    say("sign-in page: self sign-up off")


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


# --- 7. Fake applications (all names, numbers and addresses invented) --------

FAKE_COUNT = 60
FAKE_FIRST = ("Ananya", "Karan", "Meera", "Rohan", "Sneha", "Arjun", "Fatima", "Vikram", "Divya", "Imran",
              "Pooja", "Nikhil", "Ritika", "Siddharth", "Kavya", "Aditya", "Neha", "Farhan", "Ishita", "Manoj")
FAKE_LAST = ("Iyer", "Malhotra", "Nair", "Mehta", "Kulkarni", "Reddy", "Sheikh", "Singh", "Joshi", "Qureshi",
             "Verma", "Bansal", "Saxena", "Rao", "Menon", "Chopra", "Das", "Pillai", "Ghosh", "Patil")
# Stage -> how many (sums to FAKE_COUNT).
FAKE_STAGES = (("New", 10), ("Under review", 12), ("Shortlisted", 8), ("Interview", 6), ("Selected", 4),
               ("Offer sent", 3), ("Joined", 2), ("Rejected", 12), ("On hold", 3))
HRMS_STATUS = {"On hold": "Hold", "Rejected": "Rejected", "Joined": "Accepted"}
DEGREES = {
    "academic": (("graduation", "B.Sc. Mathematics"), ("graduation", "B.A. English"), ("post_graduation", "M.Sc. Chemistry"),
                 ("post_graduation", "M.A. History"), ("graduation", "B.Com.")),
    "sports": (("graduation", "B.P.Ed."), ("post_graduation", "M.P.Ed."), ("graduation", "NIS Diploma"), ("class_xii", "Class XII")),
    "operations": (("graduation", "B.A."), ("graduation", "B.Com."), ("class_xii", "Class XII")),
    "technology": (("graduation", "B.Tech. Computer Science"), ("graduation", "BCA"), ("post_graduation", "MCA")),
}
NOTICE = ("Immediate", "15 days", "30 days", "60 days", "90 days")


LOCAL_SENDER = "hiring@example.test"
# Frappe shows the Email Account's name as the sender name (email_body.replace_sender_name).
SENDER_NAME = "Sequoia HR"


def ensure_local_email_account():
    """Outgoing email to the local fake mailbox (Mailpit, compose service
    "mailpit"). No password: Mailpit accepts anything and relays nothing, so
    no email leaves this computer. A real mailbox is set up only at go-live."""
    values = {
        "email_account_name": SENDER_NAME,
        "email_id": LOCAL_SENDER,
        "enable_incoming": 0,
        "enable_outgoing": 1,
        "default_outgoing": 1,
        "smtp_server": "mailpit",
        "smtp_port": "1025",
        "use_tls": 0,
        "use_ssl_for_outgoing": 0,
        "no_smtp_authentication": 1,
        "always_use_account_email_id_as_sender": 1,
        "always_use_account_name_as_sender_name": 1,
        "send_unsubscribe_message": 0,
        "track_email_status": 0,
        "add_signature": 0,
    }
    name = frappe.db.get_value("Email Account", {"email_id": LOCAL_SENDER}, "name")
    if name and name != SENDER_NAME:
        # Named by email_account_name; renamed so applicants see "Sequoia HR".
        name = frappe.rename_doc("Email Account", name, SENDER_NAME, force=True)
    doc = frappe.get_doc("Email Account", name) if name else frappe.new_doc("Email Account")
    doc.update(values)
    doc.save(ignore_permissions=True)
    # Only this account sends: no other account may be the default.
    for other in frappe.get_all("Email Account", filters={"name": ["!=", doc.name], "default_outgoing": 1}, pluck="name"):
        frappe.db.set_value("Email Account", other, "default_outgoing", 0)
    say(f"email: outgoing to the local fake mailbox (Mailpit) as {SENDER_NAME} <{LOCAL_SENDER}>")


LOCAL_ADMIN_EMAIL = "admin@example.test"


def ensure_admin_email():
    """Administrator needs the sign-in code too (checkpoint 7). Frappe installs
    it with admin@example.com and marks that address "never email"
    (Email Unsubscribe, global), so the code would be silently dropped.
    Locally it gets a fake address that lands in Mailpit; the real address is
    set at go-live."""
    if frappe.db.get_value("User", "Administrator", "email") != LOCAL_ADMIN_EMAIL:
        frappe.db.set_value("User", "Administrator", "email", LOCAL_ADMIN_EMAIL)
    say(f"Administrator: sign-in codes go to {LOCAL_ADMIN_EMAIL} (fake mailbox)")


def ensure_interview_rounds():
    from recruitment_dashboard.hiring.setup import ensure_interview_rounds as ensure

    ensure()
    say("interview rounds: Demo class, Panel, Technical, Skill trial (with rating skills)")


def ensure_fake_applicants():
    if frappe.db.count("Job Applicant", {"email_id": ["like", "seed.%@example.test"]}) >= FAKE_COUNT:
        say(f"fake applications: {FAKE_COUNT} already present")
        return
    rng = random.Random(20261202)  # same data on every machine
    open_posts = [p for p in POSITIONS if p["open"]]
    by_category = {}
    for post in open_posts:
        by_category.setdefault(post["category"], []).append(post)
    posts = (by_category["academic"][:5] + by_category["sports"][:3]
             + by_category["operations"][:1] + by_category["technology"][:2])
    stages = [stage for stage, count in FAKE_STAGES for _ in range(count)]
    now = frappe.utils.now_datetime()
    created = 0
    for n in range(1, FAKE_COUNT + 1):
        email = f"seed.{n:02d}@example.test"
        if frappe.db.exists("Job Applicant", {"email_id": email}):
            continue
        post = posts[(n - 1) % len(posts)]
        category = post["category"]
        stage = stages[n - 1]
        received = now - timedelta(days=rng.randint(0, 40), hours=rng.randint(0, 9), minutes=rng.randint(0, 59))
        if stage == "New":
            received = now - timedelta(days=rng.randint(0, 5), hours=rng.randint(0, 9))
        reference = f"SQF-{received:%y%m%d}-FK{n:04d}"
        name = f"{FAKE_FIRST[(n * 7) % 20]} {FAKE_LAST[(n * 3) % 20]}"
        fresher = rng.random() < 0.15
        level, degree = rng.choice(DEGREES[category])
        quals = [
            {"level": "class_x", "qualification": "Class X", "board_institute_university": "CBSE",
             "passing_year": 2008 + n % 8, "percentage_grade": f"{rng.randint(60, 95)}%", "subjects": ""},
            {"level": "class_xii", "qualification": "Class XII", "board_institute_university": "CBSE",
             "passing_year": 2010 + n % 8, "percentage_grade": f"{rng.randint(60, 95)}%", "subjects": "Physics, Chemistry, Maths"},
        ]
        if level != "class_xii":
            quals.append({"level": "graduation", "qualification": degree if level == "graduation" else "B.Sc.",
                          "board_institute_university": "Example University (fake)", "passing_year": 2013 + n % 8,
                          "percentage_grade": f"{rng.randint(55, 90)}%", "subjects": ""})
        if level == "post_graduation":
            quals.append({"level": "post_graduation", "qualification": degree,
                          "board_institute_university": "Sample University (fake)", "passing_year": 2016 + n % 6,
                          "percentage_grade": f"{rng.randint(6, 9)}.{rng.randint(0, 9)}/10", "subjects": ""})
        if category == "academic" and rng.random() < 0.7:
            quals.append({"level": "bed", "qualification": "B.Ed.", "board_institute_university": "Example University (fake)",
                          "passing_year": 2018 + n % 5, "percentage_grade": f"{rng.randint(60, 85)}%", "subjects": ""})
        if category == "academic" and rng.random() < 0.6:
            quals.append({"level": "ctet", "qualification": "CTET", "board_institute_university": "CBSE",
                          "passing_year": 2019 + n % 5, "percentage_grade": "Qualified", "subjects": "Paper II"})
        months = 0 if fresher else rng.choice((6, 14, 27, 45, 63, 84, 101, 130, 150))
        experiences = [] if fresher else [{
            "designation": post["title"], "organization": "Example Public School (fake)" if category == "academic" else "Sample Academy (fake)",
            "post_held": "Full time", "from_month": f"{(received - timedelta(days=months * 30)):%Y-%m}",
            "to_month": None, "current": 1, "total_months": months,
            "total": f"{months // 12} years {months % 12} months",
        }]
        doc = frappe.get_doc({
            "doctype": "Job Applicant",
            "applicant_name": name,
            "email_id": email,
            "phone_number": f"+91 90000 {n:05d}",
            "job_title": post["post_id"],
            "status": HRMS_STATUS.get(stage, "Open"),
            "date_of_birth": f"{1985 + n % 15}-0{1 + n % 9}-1{n % 9}",
            "father_husband_name": f"{FAKE_FIRST[(n * 11) % 20]} {FAKE_LAST[(n * 3) % 20]} (fake)",
            "address_line1": f"{n} Example Road (fake)",
            "address_line2": "",
            "city": ("Gurugram", "Pune", "Kochi", "Jaipur", "Lucknow")[n % 5],
            "state": ("Haryana", "Maharashtra", "Kerala", "Rajasthan", "Uttar Pradesh")[n % 5],
            "pin_code": f"{110000 + n:06d}",
            "qualifications": quals,
            "is_fresher": int(fresher),
            "total_experience_months": months,
            "experiences": experiences,
            "current_ctc_lpa": None if fresher else round(2.5 + months / 24, 1),
            "expected_ctc_lpa": round(3.0 + months / 20, 1),
            "notice_period": rng.choice(NOTICE),
            "declaration_text_version": "decl-2026-12-v1",
            "declaration_text": "I declare that the information in this application is true and complete to the best of my knowledge. (Fake seed data.)",
            "declaration_accepted": 1,
            "declaration_typed_name": name,
            "talent_pool_consent": int(rng.random() < 0.5),
            "submission_uuid": f"00000000-0000-4000-8000-{n:012d}",
            "reference_number": reference,
            "form_version": "seed",
            "job_category": category,
            "submitted_at": received - timedelta(minutes=1),
            "received_at": received,
            "submitted_ip": "203.0.113.10",
            "hr_stage": stage,
            "hr_stage_since": received + timedelta(days=1) if stage != "New" else received,
        })
        doc.insert(set_name=reference)
        created += 1
    say(f"fake applications: {created} created ({FAKE_COUNT} in total, every stage)")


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
        ensure_fake_applicants()
        ensure_local_email_account()
        ensure_admin_email()
        ensure_interview_rounds()
        frappe.db.commit()
    except BaseException:
        frappe.db.rollback()
        raise
    finally:
        frappe.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
