import os


def ingest_file_permission(doc, ptype=None, user=None, debug=False):
    ingest_user = os.environ.get("RECRUITMENT_INGEST_USER")
    if ingest_user and user == ingest_user:
        if ptype == "read":
            try:
                import frappe
            except ImportError:
                return False
            return bool(frappe.flags.get("recruitment_ingest_saving_file"))
        return ptype == "create"
    return True


def ingest_file_query_conditions(user=None, doctype=None):
    if user and user == os.environ.get("RECRUITMENT_INGEST_USER"):
        return "1=0"
    return ""
