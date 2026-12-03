# One line of an applicant's history, also shown in the audit log (checkpoint 7).
import frappe
from frappe.model.document import Document


class HiringEvent(Document):
	def before_insert(self):
		# Every entry made during a web request keeps the address it came from,
		# so the audit log can show it. Background jobs (virus scan, emails)
		# have no request and leave it empty.
		if not self.ip_address and getattr(frappe.local, "request_ip", None):
			self.ip_address = frappe.local.request_ip
