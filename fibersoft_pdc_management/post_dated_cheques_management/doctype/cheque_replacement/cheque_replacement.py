import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from fibersoft_pdc_management.pdc import accounting
from fibersoft_pdc_management.pdc.constants import REPLACEABLE, RECEIVED
from fibersoft_pdc_management.pdc.utils import set_status, validate_cancel_permission, check_action, get_settings
from fibersoft_pdc_management.pdc.api import invoice_available_outstanding

PDC = "Post Dated Cheque"


class ChequeReplacement(Document):
	def validate(self):
		checking = getattr(self, "_action", "save") in ("save", "submit")
		if not cint(get_settings().allow_replacement):
			frappe.throw(_("Cheque replacement is disabled in PDC Settings"))
		c = frappe.get_doc(PDC, self.original_cheque)
		if c.docstatus != 1:
			frappe.throw(_("Cheque {0} is not submitted").format(c.name))
		for f in ("company", "transaction_type", "party_type", "party", "party_name", "currency"):
			self.set(f, c.get(f))
		self.original_cheque_no, self.original_amount = c.cheque_no, c.cheque_amount
		if checking:
			if c.status not in REPLACEABLE[c.transaction_type]:
				frappe.throw(_("Cheque {0} is {1} and cannot be replaced. Replaceable when: {2}").format(
					c.name, _(c.status), ", ".join(_(s) for s in REPLACEABLE[c.transaction_type])))
			self.original_status = c.status
		if flt(self.new_amount) <= 0:
			frappe.throw(_("New cheque amount must be greater than zero"))
		if not self.new_maturity_date:
			self.new_maturity_date = self.new_cheque_date
		if self.new_cheque_no == c.cheque_no and (self.new_bank or "") == (c.bank or "") and (self.new_cheque_date == str(c.cheque_date)):
			frappe.throw(_("The replacement cheque must differ from the original (number, bank or date)"))
		if c.transaction_type != RECEIVED and not (self.new_company_bank_account or c.company_bank_account):
			frappe.throw(_("Please select the Company Bank Account for the replacement cheque"))

	def before_submit(self):
		check_action("Replace")

	def on_submit(self):
		orig = frappe.get_doc(PDC, self.original_cheque)
		reversal = accounting.reverse_cheque(orig, self.replacement_date, "Replacement", self)
		self.db_set("reversal_journal_entry", reversal)
		set_status(orig, "Replaced", "Replaced", reference=self, journal_entry=reversal,
			remarks=" — ".join(x for x in (_(self.replacement_reason), self.reason_details) if x),
			update={"cheque_replacement": self.name})
		new = self.build_new_cheque(orig)
		new.flags.ignore_pdc_approval = True
		new.flags.ignore_permissions = True
		new.insert()
		new.submit()
		orig.db_set("replaced_by", new.name)
		self.db_set("new_cheque", new.name)
		if orig.dishonoured_cheque:
			frappe.db.set_value("Dishonoured Cheque", orig.dishonoured_cheque, {"recovery_status": "Replaced",
				"replacement_cheque": new.name})

	def build_new_cheque(self, orig):
		new = frappe.copy_doc(orig, ignore_no_copy=False)
		new.allocations = []
		new.update({
			"cheque_no": self.new_cheque_no, "bank": self.new_bank or orig.bank, "bank_branch": self.new_bank_branch,
			"bank_account_no": self.new_bank_account_no, "account_title": self.new_account_title or orig.account_title,
			"instrument_type": self.new_instrument_type or orig.instrument_type,
			"company_bank_account": self.new_company_bank_account or orig.company_bank_account,
			"cheque_date": self.new_cheque_date, "maturity_date": self.new_maturity_date or self.new_cheque_date,
			"cheque_amount": self.new_amount, "posting_date": self.replacement_date,
			"cheque_front_image": self.new_cheque_front_image, "cheque_back_image": self.new_cheque_back_image,
			"original_cheque": orig.name, "status": "Draft", "amended_from": None,
			"remarks": _("Replacement of {0} ({1}) via {2}").format(orig.name, orig.cheque_no, self.name),
			"current_custodian": orig.current_custodian, "current_location": orig.current_location if orig.current_location != "Bank" else "Office",
		})
		if cint(self.transfer_allocations):
			remaining = flt(self.new_amount)
			for a in orig.allocations:
				if remaining <= 0:
					break
				available = invoice_available_outstanding(a.reference_doctype, a.reference_name, exclude_cheque=orig.name)
				amt = min(flt(a.allocated_amount), available, remaining)
				if amt > 0:
					new.append("allocations", {"reference_doctype": a.reference_doctype, "reference_name": a.reference_name,
						"allocated_amount": flt(amt, 2)})
					remaining -= amt
		return new

	def before_cancel(self):
		validate_cancel_permission(self)
		if self.new_cheque:
			status = frappe.db.get_value(PDC, self.new_cheque, "status")
			if status not in ("Received", "In Custody", "Issued", "Delivered", "Expired", "Cancelled"):
				frappe.throw(_("Replacement cheque {0} is already {1}; reverse it first.").format(self.new_cheque, _(status)))
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", "PDC Event", "Post Dated Cheque")

	def on_cancel(self):
		frappe.db.set_value(PDC, self.original_cheque, "replaced_by", None, update_modified=False)
		orig_dishonour = frappe.db.get_value(PDC, self.original_cheque, "dishonoured_cheque")
		if orig_dishonour:
			frappe.db.set_value("Dishonoured Cheque", orig_dishonour, {"recovery_status": "Pending", "replacement_cheque": None})
		if self.new_cheque:
			new = frappe.get_doc(PDC, self.new_cheque)
			if new.docstatus == 1:
				new.flags.from_replacement_cancel = True
				new.cancellation_remarks = new.cancellation_remarks or _("Replacement {0} cancelled").format(self.name)
				new.db_set("cancellation_remarks", new.cancellation_remarks)
				new.flags.ignore_permissions = True
				new.cancel()
		orig = frappe.get_doc(PDC, self.original_cheque)
		accounting.cancel_entries([self.reversal_journal_entry])
		accounting.recompute_position(orig)
		set_status(orig, self.original_status or orig.previous_status, "Replacement Cancelled", reference=self,
			update={"replaced_by": None, "cheque_replacement": None})
