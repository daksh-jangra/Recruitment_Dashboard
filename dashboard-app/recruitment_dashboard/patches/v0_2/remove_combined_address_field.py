"""Remove the single "Address" field; the form now sends line 1, line 2,
city, state and PIN separately (see fixtures/custom_field.json).

Frappe keeps the old database column (Custom Field deletion does not drop
columns); it holds no data outside local test sites.
"""

import frappe


def execute():
    name = "Job Applicant-address"
    if frappe.db.exists("Custom Field", name):
        frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
        frappe.clear_cache(doctype="Job Applicant")
