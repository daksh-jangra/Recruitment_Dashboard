"""Give every existing applicant the first stage, "New".

Applications received before the Stage field existed have no stage. New
applications get "New" from the field's default. The stage-since time is the
time the application was received.
"""

import frappe
from frappe.utils.fixtures import sync_fixtures


def execute():
    # Frappe syncs fixtures after post-model-sync patches (frappe/migrate.py),
    # so add our Custom Fields (including hr_stage) first.
    sync_fixtures("recruitment_dashboard")
    frappe.clear_cache(doctype="Job Applicant")
    if not frappe.db.has_column("Job Applicant", "hr_stage"):
        return
    frappe.db.sql(
        """update `tabJob Applicant`
           set hr_stage = 'New'
           where hr_stage is null or hr_stage = ''"""
    )
    frappe.db.sql(
        """update `tabJob Applicant`
           set hr_stage_since = coalesce(received_at, creation)
           where hr_stage_since is null"""
    )
