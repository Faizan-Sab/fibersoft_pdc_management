import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from fibersoft_pdc_management.pdc import accounting
from fibersoft_pdc_management.pdc.constants import RETURNABLE, RECEIVED
from fibersoft_pdc_management.pdc.utils import set_status, validate_cancel_permission, check_action

PDC = "Post Dated Cheque"


class ChequeReturn(Document):
	def validate(self):
		checking = getattr(self, "_action", "save") in ("save", "submit")
		c = frappe.get_doc(PDC, self.cheque)
		if c.docstatus != 1:
			frappe.throw(_("Cheque {0} is not submitted").format(c.name))
		for f in ("company", "transaction_type", "party_type", "party", "party_name", "cheque_no", "currency", "cheque_amount"):
			self.set(f, c.get(f))
		if checking:
			if c.status not in RETURNABLE[c.transaction_type]:
				frappe.throw(_("Cheque {0} is {1} and cannot be returned. Returnable when: {2}").format(
					c.name, _(c.status), ", ".join(_(s) for s in RETURNABLE[c.transaction_type])))
			self.cheque_status = c.status
		if getdate(self.return_date) < getdate(c.posting_date):
			frappe.throw(_("Return Date cannot be before the cheque posting date"))

	def before_submit(self):
		check_action("Return")

	def on_submit(self):
		cheque = frappe.get_doc(PDC, self.cheque)
		reversal = accounting.reverse_cheque(cheque, self.return_date, "Return", self)
		self.db_set("reversal_journal_entry", reversal)
		location = ("Customer" if cheque.party_type == "Customer" else "Other") if cheque.transaction_type == RECEIVED else "Office"
		set_status(cheque, "Returned", "Returned", reference=self, journal_entry=reversal,
			remarks=" — ".join(x for x in (_(self.return_reason), self.reason_details) if x),
			update={"cheque_return": self.name, "return_date": self.return_date, "current_location": location,
				"handed_over_to": self.counterparty_person or cheque.handed_over_to})
		if cheque.dishonoured_cheque and cheque.status == "Returned":
			frappe.db.set_value("Dishonoured Cheque", cheque.dishonoured_cheque, "recovery_status", "Returned")

	def before_cancel(self):
		validate_cancel_permission(self)
		if frappe.db.get_value(PDC, self.cheque, "status") != "Returned":
			frappe.throw(_("Cheque {0} is no longer in Returned status").format(self.cheque))
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", "PDC Event", "Post Dated Cheque")

	def on_cancel(self):
		cheque = frappe.get_doc(PDC, self.cheque)
		accounting.cancel_entries([self.reversal_journal_entry])
		accounting.recompute_position(cheque)
		set_status(cheque, self.cheque_status or cheque.previous_status, "Return Cancelled", reference=self,
			update={"cheque_return": None, "return_date": None})
		if cheque.dishonoured_cheque and self.cheque_status == "Dishonoured":
			frappe.db.set_value("Dishonoured Cheque", cheque.dishonoured_cheque, "recovery_status", "Pending")
