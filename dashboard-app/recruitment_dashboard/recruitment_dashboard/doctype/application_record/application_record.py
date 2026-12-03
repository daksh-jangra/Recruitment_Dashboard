# Controller required by Frappe for every non-custom DocType; no custom logic.
from frappe.model.document import Document


class ApplicationRecord(Document):
	pass
