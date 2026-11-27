import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from fibersoft_pdc_management.pdc import accounting
from fibersoft_pdc_management.pdc.constants import RECEIVED, DEPOSITABLE
from fibersoft_pdc_management.pdc.utils import (
	set_status, validate_approval, validate_cancel_permission, check_action, check_bank_account_allowed,
)

PDC = "Post Dated Cheque"


class ChequeDeposit(Document):
	def validate(self):
		if self.docstatus == 0:
			self.status = "Draft"
		check_bank_account_allowed(self.bank_account)
		ba = frappe.db.get_value("Bank Account", self.bank_account, ["company", "account", "is_company_account"], as_dict=True)
		if not ba or not ba.is_company_account:
			frappe.throw(_("Destination must be a company Bank Account"))
		if ba.company and ba.company != self.company:
			frappe.throw(_("Bank Account {0} belongs to another company").format(self.bank_account))
		self.bank_gl_account = ba.account
		seen = set()
		total = 0.0
		checking = getattr(self, "_action", "save") in ("save", "submit")
		for row in self.cheques:
			if row.cheque in seen:
				frappe.throw(_("Row {0}: cheque {1} is listed twice").format(row.idx, row.cheque))
			seen.add(row.cheque)
			c = frappe.db.get_value(PDC, row.cheque, ["docstatus", "status", "company", "transaction_type", "party_type", "party",
				"party_name", "cheque_no", "bank", "cheque_date", "maturity_date", "currency", "cheque_amount", "base_cheque_amount"], as_dict=True)
			if not c or c.docstatus != 1:
				frappe.throw(_("Row {0}: cheque {1} is not submitted").format(row.idx, row.cheque))
			if c.transaction_type != RECEIVED:
				frappe.throw(_("Row {0}: only received cheques can be deposited").format(row.idx))
			if c.company != self.company:
				frappe.throw(_("Row {0}: cheque {1} belongs to another company").format(row.idx, row.cheque))
			if checking and c.status not in DEPOSITABLE:
				frappe.throw(_("Row {0}: cheque {1} is {2} and cannot be deposited").format(row.idx, row.cheque, _(c.status)))
			row.update({"party_type": c.party_type, "party": c.party, "party_name": c.party_name, "cheque_no": c.cheque_no,
				"bank": c.bank, "cheque_date": c.cheque_date, "maturity_date": c.maturity_date, "currency": c.currency,
				"amount": c.cheque_amount, "base_amount": c.base_cheque_amount})
			if checking:
				row.clearance_status = c.status
			if getdate(c.maturity_date) > getdate(self.deposit_date):
				frappe.msgprint(_("Row {0}: cheque {1} matures on {2}, after the deposit date.").format(
					row.idx, row.cheque_no, frappe.format(c.maturity_date, {"fieldtype": "Date"})), indicator="orange", alert=True)
			total += flt(c.base_cheque_amount)
		self.total_cheques = len(self.cheques)
		self.total_amount = flt(total, 2)

	def before_submit(self):
		check_action("Deposit")
		validate_approval(self)
		self.deposited_by = frappe.session.user

	def on_submit(self):
		for row in self.cheques:
			cheque = frappe.get_doc(PDC, row.cheque)
			je = accounting.post_deposit(cheque, self)
			set_status(cheque, "Deposited", "Deposited", reference=self, journal_entry=je, update={
				"cheque_deposit": self.name, "deposit_date": self.deposit_date, "deposited_by": frappe.session.user,
				"current_location": "Bank", "company_bank_account": cheque.company_bank_account or self.bank_account,
			})
			row.db_set({"journal_entry": je, "previous_status": row.clearance_status, "clearance_status": "Deposited"})
		self.db_set("status", "Deposited")
		update_deposit_status(self.name)

	def before_cancel(self):
		validate_cancel_permission(self)
		for row in self.cheques:
			status = frappe.db.get_value(PDC, row.cheque, "status")
			if status not in ("Deposited", "Submitted for Clearance"):
				frappe.throw(_("Cheque {0} is already {1}. Cancel the clearance / dishonour first.").format(row.cheque, _(status)))
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", "PDC Event", "Post Dated Cheque")

	def on_cancel(self):
		for row in self.cheques:
			cheque = frappe.get_doc(PDC, row.cheque)
			accounting.cancel_entries(accounting.entries_for_reference(cheque.name, self.name))
			accounting.recompute_position(cheque)
			back = row.previous_status if row.previous_status in DEPOSITABLE else "In Custody"
			set_status(cheque, back, "Deposit Cancelled", reference=self, update={
				"cheque_deposit": None, "deposit_date": None, "deposited_by": None, "current_location": "Office"})
		self.db_set("status", "Cancelled")

	@frappe.whitelist()
	def submit_for_clearance(self):
		check_action("Deposit")
		if self.docstatus != 1:
			frappe.throw(_("Submit the deposit first"))
		count = 0
		for row in self.cheques:
			cheque = frappe.get_doc(PDC, row.cheque)
			if cheque.status == "Deposited":
				set_status(cheque, "Submitted for Clearance", "Submitted for Clearance", reference=self)
				count += 1
		update_deposit_status(self.name)
		return count


def update_deposit_status(name):
	if not name:
		return
	dep = frappe.get_doc("Cheque Deposit", name)
	if dep.docstatus != 1:
		return
	counts = {"cleared": [0, 0.0], "dishonoured": [0, 0.0], "pending": [0, 0.0], "other": [0, 0.0]}
	submitted_for_clearance = 0
	for row in dep.cheques:
		c = frappe.db.get_value(PDC, row.cheque, ["status", "base_cheque_amount", "cheque_deposit", "dishonour_count"], as_dict=True)
		status = c.status
		if c.cheque_deposit and c.cheque_deposit != dep.name:
			# re-deposited in a later batch: in this batch it was dishonoured
			status = "Dishonoured" if c.dishonour_count else status
		if status in ("Realized",):
			key = "cleared"
		elif status in ("Dishonoured", "Replaced", "Returned") and c.dishonour_count:
			key = "dishonoured"
		elif status in ("Deposited", "Submitted for Clearance"):
			key = "pending"
			submitted_for_clearance += 1 if status == "Submitted for Clearance" else 0
		else:
			key = "other"
		counts[key][0] += 1
		counts[key][1] += flt(c.base_cheque_amount)
		if row.clearance_status != status:
			row.db_set("clearance_status", status, update_modified=False)
	total = len(dep.cheques)
	cl, ds, pe = counts["cleared"][0], counts["dishonoured"][0], counts["pending"][0]
	if pe == total:
		status = "Submitted for Clearance" if submitted_for_clearance == total else "Deposited"
	elif pe:
		status = "Partially Cleared" if cl else ("Partially Dishonoured" if ds else "Deposited")
	elif cl == total:
		status = "Cleared"
	elif ds == total:
		status = "Dishonoured"
	else:
		status = "Completed"
	dep.db_set({
		"status": status,
		"cleared_count": cl, "cleared_amount": flt(counts["cleared"][1], 2),
		"dishonoured_count": ds, "dishonoured_amount": flt(counts["dishonoured"][1], 2),
		"pending_count": pe, "pending_amount": flt(counts["pending"][1], 2),
	}, update_modified=False)
