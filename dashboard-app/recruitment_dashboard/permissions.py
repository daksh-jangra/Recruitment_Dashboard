"""File permission hooks for the ingest service account.

Frappe v15 runs has_permission hooks newest-app-first and uses the first
answer that is not None (frappe.permissions.has_controller_permissions).
These hooks therefore return None for everyone except the ingest user, so
Frappe's own File check (private file -> permission on the attached Job
Applicant) still decides for staff. Returning True here would skip that
check and expose every private CV.
"""

import os


def _ingest_user():
    return os.environ.get("RECRUITMENT_INGEST_USER") or None


def ingest_file_permission(doc, ptype=None, user=None, debug=False):
    ingest_user = _ingest_user()
    if not ingest_user or user != ingest_user:
        return None
    if ptype == "create":
        return True
    if ptype == "read":
        # Frappe reads the new File back while inserting it; allowed only
        # inside the ingest endpoint's own save step.
        try:
            import frappe
        except ImportError:
            return False
        return bool(frappe.flags.get("recruitment_ingest_saving_file"))
    return False


def ingest_file_query_conditions(user=None, doctype=None):
    ingest_user = _ingest_user()
    if ingest_user and user == ingest_user:
        return "1=0"
    return ""
