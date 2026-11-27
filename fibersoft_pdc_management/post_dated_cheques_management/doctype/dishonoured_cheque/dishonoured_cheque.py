import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from fibersoft_pdc_management.pdc import accounting
from fibersoft_pdc_management.pdc.constants import DISHONOURABLE
from fibersoft_pdc_management.pdc.utils import (
	set_status, validate_approval, validate_cancel_permission, check_action, get_settings,
)
from fibersoft_pdc_management.post_dated_cheques_management.doctype.cheque_deposit.cheque_deposit import update_deposit_status

PDC = "Post Dated Cheque"


class DishonouredCheque(Document):
	def validate(self):
		checking = getattr(self, "_action", "save") in ("save", "submit")
		c = frappe.get_doc(PDC, self.cheque)
		if c.docstatus != 1:
			frappe.throw(_("Cheque {0} is not submitted").format(self.cheque))
		for f in ("company", "transaction_type", "party_type", "party", "party_name", "cheque_no", "currency"):
			self.set(f, c.get(f))
		self.original_amount = c.cheque_amount
		if checking:
			if c.status not in DISHONOURABLE[c.transaction_type]:
				frappe.throw(_("Cheque {0} is {1}. Only cheques that are {2} can be dishonoured.").format(
					c.name, _(c.status), ", ".join(_(s) for s in DISHONOURABLE[c.transaction_type])))
			self.cheque_status = c.status
			open_doc = frappe.db.get_value("Dishonoured Cheque", {"cheque": c.name, "docstatus": 1, "name": ["!=", self.name],
				"recovery_status": ["not in", ["Recovered", "Replaced", "Returned", "Written Off"]]}, "name")
			if open_doc and c.status == "Dishonoured":
				frappe.throw(_("Cheque already has an open dishonour record {0}").format(open_doc))
		if getdate(self.dishonour_date) < getdate(c.posting_date):
			frappe.throw(_("Dishonour Date cannot be before the cheque posting date"))
		if cint(get_settings().require_dishonour_reason) and not self.dishonour_reason:
			frappe.throw(_("Please select the Dishonour Reason"), title=_("Reason Required"))
		if self.dishonour_reason == "Other" and not (self.reason_details or "").strip():
			frappe.throw(_("Please describe the reason"))
		if flt(self.bank_charges) < 0:
			frappe.throw(_("Bank charges cannot be negative"))
		if flt(self.bank_charges) and not self.bank_account:
			self.bank_account = (frappe.db.get_value("Cheque Deposit", c.cheque_deposit, "bank_account") if c.cheque_deposit else None) \
				or c.company_bank_account
		if self.bank_account:
			self.bank_gl_account = frappe.db.get_value("Bank Account", self.bank_account, "account")
		for fu in self.follow_ups or []:
			fu.user = fu.user or frappe.session.user
		if not self.responsible_user:
			self.responsible_user = c.responsible_user

	def before_submit(self):
		check_action("Dishonour")
		validate_approval(self)

	def on_submit(self):
		cheque = frappe.get_doc(PDC, self.cheque)
		reversal = accounting.reverse_cheque(cheque, self.dishonour_date, "Dishonour", self, dishonour=True)
		charges = accounting.post_dishonour_charges(cheque, self)
		self.db_set({"reversal_journal_entry": reversal, "charges_journal_entry": charges,
			"outstanding_amount": cheque.cheque_amount})
		set_status(cheque, "Dishonoured", "Dishonoured", reference=self, journal_entry=reversal,
			remarks=" — ".join(x for x in (_(self.dishonour_reason or ""), self.reason_details, self.bank_memo_no and _("Memo {0}").format(self.bank_memo_no)) if x), update={
				"dishonoured_cheque": self.name, "dishonour_date": self.dishonour_date,
				"dishonour_count": cint(cheque.dishonour_count) + 1,
				"current_location": "Bank" if cheque.transaction_type == "Received" else cheque.current_location,
			})
		if cheque.cheque_deposit:
			update_deposit_status(cheque.cheque_deposit)
		self.create_follow_up_todo()
		from fibersoft_pdc_management.pdc.notifications import send_dishonour_alert
		send_dishonour_alert(self, cheque)

	def create_follow_up_todo(self):
		if not (self.responsible_user and self.follow_up_date):
			return
		try:
			from frappe.desk.form.assign_to import add
			add({"assign_to": [self.responsible_user], "doctype": self.doctype, "name": self.name, "date": self.follow_up_date,
				"description": _("Recovery follow-up for dishonoured cheque {0} ({1})").format(self.cheque_no, self.party_name)})
		except Exception:
			frappe.log_error(title="PDC follow-up assignment failed")

	def before_cancel(self):
		validate_cancel_permission(self)
		status = frappe.db.get_value(PDC, self.cheque, "status")
		if status != "Dishonoured" or frappe.db.get_value(PDC, self.cheque, "dishonoured_cheque") != self.name:
			frappe.throw(_("Cheque {0} has moved on ({1}). Cancel the later transaction first.").format(self.cheque, _(status)))
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", "PDC Event", "Post Dated Cheque", "ToDo")

	def on_cancel(self):
		cheque = frappe.get_doc(PDC, self.cheque)
		accounting.cancel_entries([self.charges_journal_entry, self.reversal_journal_entry])
		accounting.recompute_position(cheque)
		set_status(cheque, self.cheque_status or cheque.previous_status, "Dishonour Cancelled", reference=self, update={
			"dishonoured_cheque": None, "dishonour_date": None, "dishonour_count": max(cint(cheque.dishonour_count) - 1, 0)})
		if cheque.cheque_deposit:
			update_deposit_status(cheque.cheque_deposit)

	def on_update_after_submit(self):
		for fu in self.follow_ups or []:
			if not fu.user:
				fu.db_set("user", frappe.session.user)
		if self.has_value_changed("follow_up_date"):
			self.create_follow_up_todo()
