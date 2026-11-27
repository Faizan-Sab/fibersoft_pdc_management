import frappe
from frappe import _
from frappe.model.document import Document


class PDCEvent(Document):
	"""Permanent, append-only lifecycle history of a cheque."""

	def validate(self):
		if not self.is_new():
			frappe.throw(_("Cheque events are permanent and cannot be modified"))

	def on_trash(self):
		if frappe.session.user != "Administrator" and not frappe.flags.in_uninstall:
			frappe.throw(_("Cheque events are permanent and cannot be deleted"))
