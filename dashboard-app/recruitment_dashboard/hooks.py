app_name = "recruitment_dashboard"
app_title = "Recruitment Dashboard"
app_publisher = "Recruitment Dashboard"
app_description = "Recruitment application review extension for Frappe HRMS"

fixtures = ["Custom Field"]

has_permission = {
    "File": "recruitment_dashboard.permissions.ingest_file_permission",
}

permission_query_conditions = {
    "File": "recruitment_dashboard.permissions.ingest_file_query_conditions",
}

# --- HR screen (/hiring) ---------------------------------------------------

# HR roles: no Desk access, home page /hiring, no document permissions.
after_install = "recruitment_dashboard.hiring.setup.ensure_roles"
after_migrate = ["recruitment_dashboard.hiring.setup.after_migrate"]

# HR accounts may only reach the HR screen and the sign-in pages.
before_request = ["recruitment_dashboard.hiring.guard.before_request"]

# /hiring/<screen> is served by www/hiring.py. ("/hr" is HRMS's roster page.)
website_route_rules = [
    {"from_route": "/hiring/<path:app_path>", "to_route": "hiring"},
]

# Restyle Frappe's sign-in page; every rule is limited to body[data-path="login"].
# "?v=<version>" makes browsers fetch the new file after each update instead of
# reusing a saved copy (Frappe sends no Cache-Control for /assets files).
# Kept equal to __version__ by a unit test (test_hiring_rules.py).
web_include_css = ["/assets/recruitment_dashboard/hiring/login.css?v=0.3.16"]
# On the code step, say which address the code went to (review 2026-12-08).
web_include_js = ["/assets/recruitment_dashboard/hiring/login.js?v=0.3.16"]

# --- Documents (phase 3, checkpoint 4) ---------------------------------------

# Virus scan, photo metadata removal and the first application record for any
# applicant still waiting (also catches up if the scanner was down).
scheduler_events = {
    # Checkpoint 8: delete rejected applications whose time is up (long queue).
    "daily_long": ["recruitment_dashboard.hiring.retention.run_clean_out"],
    "cron": {
        "*/5 * * * *": [
            "recruitment_dashboard.hiring.documents.process_waiting",
            # Our own interview reminders (HRMS's are switched off in HR Settings).
            "recruitment_dashboard.hiring.interviews.send_reminders",
        ],
    },
}

# Protective headers on document and record replies.
after_request = [
    "recruitment_dashboard.hiring.api.file_response_headers",
    # Records "Account locked" in the audit log (checkpoint 7).
    "recruitment_dashboard.hiring.audit.record_lockout",
]
