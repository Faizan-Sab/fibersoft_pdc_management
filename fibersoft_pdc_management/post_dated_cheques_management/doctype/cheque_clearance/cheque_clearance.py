import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from fibersoft_pdc_management.pdc import accounting
from fibersoft_pdc_management.pdc.constants import RECEIVED, ISSUED, CLEARABLE
from fibersoft_pdc_management.pdc.utils import (
	set_status, validate_approval, validate_cancel_permission, check_action, check_bank_account_allowed, get_settings,
)
from fibersoft_pdc_management.post_dated_cheques_management.doctype.cheque_deposit.cheque_deposit import update_deposit_status

PDC = "Post Dated Cheque"


class ChequeClearance(Document):
	def validate(self):
		checking = getattr(self, "_action", "save") in ("save", "submit")
		check_bank_account_allowed(self.bank_account)
		ba = frappe.db.get_value("Bank Account", self.bank_account, ["company", "account", "is_company_account"], as_dict=True)
		if not ba or not ba.account:
			frappe.throw(_("Bank Account {0} must be linked to a ledger account").format(self.bank_account))
		if ba.company and ba.company != self.company:
			frappe.throw(_("Bank Account {0} belongs to another company").format(self.bank_account))
		self.bank_gl_account = ba.account
		if self.cheque_deposit:
			dep = frappe.db.get_value("Cheque Deposit", self.cheque_deposit, ["docstatus", "company"], as_dict=True)
			if not dep or dep.docstatus != 1 or dep.company != self.company:
				frappe.throw(_("Deposit batch {0} is not a submitted deposit of this company").format(self.cheque_deposit))
		seen = set()
		totals = dict(amount=0.0, realized=0.0, charges=0.0, wht=0.0)
		for row in self.items:
			if row.cheque in seen:
				frappe.throw(_("Row {0}: cheque {1} is listed twice").format(row.idx, row.cheque))
			seen.add(row.cheque)
			c = frappe.db.get_value(PDC, row.cheque, ["docstatus", "status", "company", "transaction_type", "party_type", "party",
				"party_name", "cheque_no", "currency", "cheque_amount", "exchange_rate", "cheque_deposit", "company_bank_account"], as_dict=True)
			if not c or c.docstatus != 1:
				frappe.throw(_("Row {0}: cheque {1} is not submitted").format(row.idx, row.cheque))
			if c.company != self.company or c.transaction_type != self.transaction_type:
				frappe.throw(_("Row {0}: cheque {1} does not match the company / transaction type").format(row.idx, row.cheque))
			if checking and c.status not in CLEARABLE[c.transaction_type]:
				frappe.throw(_("Row {0}: cheque {1} is {2}. {3} cheques can be cleared only when {4}.").format(
					row.idx, row.cheque, _(c.status), _(c.transaction_type), ", ".join(_(s) for s in CLEARABLE[c.transaction_type])))
			if self.cheque_deposit and c.cheque_deposit != self.cheque_deposit:
				frappe.throw(_("Row {0}: cheque {1} is not part of deposit {2}").format(row.idx, row.cheque, self.cheque_deposit))
			if c.transaction_type == ISSUED and c.company_bank_account and c.company_bank_account != self.bank_account:
				frappe.msgprint(_("Row {0}: cheque {1} was issued from {2}").format(row.idx, row.cheque_no, c.company_bank_account),
					indicator="orange", alert=True)
			row.update({"party_type": c.party_type, "party": c.party, "party_name": c.party_name, "cheque_no": c.cheque_no,
				"currency": c.currency, "cheque_amount": c.cheque_amount})
			if not flt(row.exchange_rate):
				row.exchange_rate = c.exchange_rate
			for f in ("realized_amount", "bank_charges", "withholding_tax"):
				row.set(f, flt(row.get(f), 2))
				if row.get(f) < 0:
					frappe.throw(_("Row {0}: negative amounts are not allowed").format(row.idx))
			if c.transaction_type == RECEIVED:
				settled = flt(row.realized_amount + row.bank_charges + row.withholding_tax, 2)
				if abs(settled - flt(c.cheque_amount)) > 0.009:
					frappe.throw(_("Row {0}: Realized + Bank Charges + Withholding Tax ({1}) must equal the cheque amount ({2}). "
						"A cheque is realized in full; record a dishonour if the bank refused it.").format(
						row.idx, settled, c.cheque_amount), title=_("Amount Mismatch"))
			else:
				if flt(row.withholding_tax):
					frappe.throw(_("Row {0}: withholding tax does not apply to issued cheque clearance").format(row.idx))
				if abs(flt(row.realized_amount) - flt(c.cheque_amount)) > 0.009:
					frappe.throw(_("Row {0}: the cleared amount must equal the cheque amount {1}").format(row.idx, c.cheque_amount))
			rate = flt(row.exchange_rate) or 1
			totals["amount"] += flt(c.cheque_amount) * rate
			totals["realized"] += row.realized_amount * rate
			totals["charges"] += row.bank_charges * rate
			totals["wht"] += row.withholding_tax * rate
		self.total_cheque_amount = flt(totals["amount"], 2)
		self.total_realized_amount = flt(totals["realized"], 2)
		self.total_bank_charges = flt(totals["charges"], 2)
		self.total_withholding_tax = flt(totals["wht"], 2)

	def before_submit(self):
		check_action("Clear")
		validate_approval(self)
		self.cleared_by = frappe.session.user
		if self.cheque_deposit and not cint(get_settings().allow_partial_clearance):
			pending = frappe.get_all(PDC, filters={"cheque_deposit": self.cheque_deposit,
				"status": ["in", ["Deposited", "Submitted for Clearance"]]}, pluck="name")
			missing = set(pending) - {r.cheque for r in self.items}
			if missing:
				frappe.throw(_("Partial clearance of deposit batches is disabled. Include all pending cheques: {0}").format(
					", ".join(sorted(missing))))

	def on_submit(self):
		deposits = set()
		for row in self.items:
			cheque = frappe.get_doc(PDC, row.cheque)
			prev = cheque.status
			je = accounting.post_clearance(cheque, row, self)
			final = "Realized" if cheque.transaction_type == RECEIVED else "Cleared"
			set_status(cheque, final, final, reference=self, journal_entry=je, amount=row.realized_amount, update={
				"cheque_clearance": self.name, "clearance_date": self.clearance_date, "cleared_by": frappe.session.user,
				"realized_amount": row.realized_amount, "bank_charges": row.bank_charges,
				"withholding_tax": row.withholding_tax, "bank_reference": row.bank_reference or self.bank_reference,
				"current_location": "Bank",
			})
			row.db_set({"journal_entry": je, "previous_status": prev})
			if cheque.dishonoured_cheque:
				frappe.db.set_value("Dishonoured Cheque", cheque.dishonoured_cheque, {"recovery_status": "Recovered",
					"recovered_amount": cheque.cheque_amount})
			if cheque.cheque_deposit:
				deposits.add(cheque.cheque_deposit)
		for d in deposits:
			update_deposit_status(d)

	def before_cancel(self):
		validate_cancel_permission(self)
		for row in self.items:
			status = frappe.db.get_value(PDC, row.cheque, "status")
			if status not in ("Realized", "Cleared"):
				frappe.throw(_("Cheque {0} is now {1}; cancel the later transaction first.").format(row.cheque, _(status)))
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", "PDC Event", "Post Dated Cheque")

	def on_cancel(self):
		deposits = set()
		for row in self.items:
			cheque = frappe.get_doc(PDC, row.cheque)
			accounting.cancel_entries(accounting.entries_for_reference(cheque.name, self.name))
			accounting.recompute_position(cheque)
			set_status(cheque, row.previous_status or ("Submitted for Clearance" if cheque.transaction_type == RECEIVED else "Issued"),
				"Clearance Cancelled", reference=self, update={"cheque_clearance": None, "clearance_date": None, "cleared_by": None,
				"realized_amount": 0, "bank_charges": 0, "withholding_tax": 0, "bank_reference": None})
			if cheque.cheque_deposit:
				deposits.add(cheque.cheque_deposit)
		for d in deposits:
			update_deposit_status(d)
