import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import cint, flt, getdate, nowdate, now_datetime, date_diff

from fibersoft_pdc_management.pdc import accounting
from fibersoft_pdc_management.pdc.constants import (
	RECEIVED, ISSUED, METHOD_MEMO, CANCELLABLE, OPEN_STATUSES,
)
from fibersoft_pdc_management.pdc.utils import (
	get_settings, get_party_account, get_party_name, company_currency, set_status, log_event,
	validate_approval, validate_cancel_permission, check_bank_account_allowed, get_accounting_method,
	allowed_actions, check_action,
)


class PostDatedCheque(Document):
	def autoname(self):
		settings = get_settings()
		series = (settings.received_naming_series if self.transaction_type == RECEIVED else settings.issued_naming_series) \
			or ("PDC-RCV-.YYYY.-" if self.transaction_type == RECEIVED else "PDC-ISS-.YYYY.-")
		if "#" not in series:
			series = series + ".#####"
		self.naming_series = series
		self.name = make_autoname(series, doc=self)

	def onload(self):
		self.set_onload("allowed_actions", allowed_actions())
		self.set_onload("accounting_method", get_accounting_method(self))

	# ------------------------------------------------------------ validation
	def validate(self):
		settings = get_settings()
		if self.transaction_type == RECEIVED and not cint(settings.enable_received_cheques):
			frappe.throw(_("Received cheques are disabled in PDC Settings"))
		if self.transaction_type == ISSUED and not cint(settings.enable_issued_cheques):
			frappe.throw(_("Issued cheques are disabled in PDC Settings"))
		if self.docstatus == 0 and self.status not in ("Draft", "Approved"):
			self.status = "Draft"
		self.set_party_details()
		self.set_amounts()
		self.validate_dates()
		self.validate_duplicate()
		self.validate_allocations()
		self.validate_bank_account()
		self.set_days_to_maturity()
		if not self.responsible_user:
			self.responsible_user = frappe.session.user
		if self.docstatus == 0 and self.status == "Approved" and self.has_value_changed_after_approval():
			self.status = "Draft"
			self.approved_by = None
			self.approved_on = None
			frappe.msgprint(_("Cheque details changed after approval. Approval has been reset."), alert=True)

	def has_value_changed_after_approval(self):
		before = self.get_doc_before_save()
		if not before or before.status != "Approved":
			return False
		watched = ("cheque_amount", "party", "cheque_no", "cheque_date", "maturity_date", "company_bank_account", "currency")
		return any(before.get(f) != self.get(f) for f in watched)

	def set_party_details(self):
		if self.party_type == "Other":
			self.party = None
			if self.purpose == "Against Invoices":
				self.purpose = "Other"
		elif not self.party:
			frappe.throw(_("Please select the {0}").format(_(self.party_type)))
		else:
			name = get_party_name(self.party_type, self.party)
			if name:
				self.party_name = name
			if not self.party_account or frappe.db.get_value("Account", self.party_account, "company") != self.company:
				self.party_account = get_party_account(self.party_type, self.party, self.company)
		if not self.party_name:
			self.party_name = self.party or _("Other")
		if self.party_type == "Other" and self.purpose != "Security Cheque" and not self.party_account \
				and get_accounting_method(self) != METHOD_MEMO:
			frappe.throw(_("Please set the Counter Account for a cheque of party type Other"))
		if self.party_type == "Other" and self.party_account:
			acc_type = frappe.db.get_value("Account", self.party_account, "account_type")
			if acc_type in ("Receivable", "Payable"):
				frappe.throw(_("For party type Other, the counter account cannot be a Receivable/Payable account"))

	def set_amounts(self):
		ccy = company_currency(self.company)
		if not self.currency:
			self.currency = ccy
		if self.currency == ccy:
			self.exchange_rate = 1
		elif flt(self.exchange_rate) <= 0:
			from erpnext.setup.utils import get_exchange_rate
			self.exchange_rate = get_exchange_rate(self.currency, ccy, self.posting_date) or 1
		if flt(self.cheque_amount) <= 0:
			frappe.throw(_("Cheque Amount must be greater than zero"))
		self.cheque_amount = flt(self.cheque_amount, 2)
		self.base_cheque_amount = flt(self.cheque_amount * flt(self.exchange_rate), 2)

	def validate_dates(self):
		if not self.cheque_date:
			frappe.throw(_("Cheque Date is required"))
		if not self.maturity_date:
			self.maturity_date = self.cheque_date
		if getdate(self.maturity_date) < getdate(self.cheque_date):
			frappe.throw(_("Maturity Date cannot be before the Cheque Date"))

	def set_days_to_maturity(self):
		self.days_to_maturity = date_diff(self.maturity_date, nowdate()) if self.maturity_date else 0

	def validate_duplicate(self):
		filters = {
			"company": self.company, "transaction_type": self.transaction_type, "cheque_no": self.cheque_no,
			"docstatus": ["<", 2], "name": ["!=", self.name or ""],
		}
		if self.transaction_type == RECEIVED:
			filters["bank"] = self.bank or ["in", ["", None]]
			if self.bank_account_no:
				filters["bank_account_no"] = self.bank_account_no
		else:
			filters["company_bank_account"] = self.company_bank_account or ["in", ["", None]]
		dup = frappe.db.get_value("Post Dated Cheque", filters, ["name", "status"], as_dict=True)
		if dup:
			frappe.throw(_("Cheque number {0} already exists for this bank and company in {1} (status {2}).").format(
				self.cheque_no, frappe.utils.get_link_to_form("Post Dated Cheque", dup.name), _(dup.status)),
				title=_("Duplicate Cheque"))

	def validate_allocations(self):
		settings = get_settings()
		rows = [r for r in self.get("allocations") or []]
		if self.purpose in ("Security Cheque",) and rows:
			frappe.throw(_("Security cheques cannot be allocated against invoices"))
		if self.party_type not in ("Customer", "Supplier") and rows:
			frappe.throw(_("Invoice allocation is only possible for Customers and Suppliers"))
		if len(rows) > 1 and not cint(settings.allow_multiple_invoice_allocations):
			frappe.throw(_("Multiple invoice allocations are disabled in PDC Settings"))
		expected = "Sales Invoice" if self.party_type == "Customer" else "Purchase Invoice"
		seen = set()
		total = 0.0
		from fibersoft_pdc_management.pdc.api import invoice_available_outstanding
		for r in rows:
			if r.reference_doctype != expected:
				frappe.throw(_("Row {0}: only {1} can be allocated for party type {2}").format(r.idx, _(expected), _(self.party_type)))
			if (r.reference_doctype, r.reference_name) in seen:
				frappe.throw(_("Row {0}: invoice {1} is allocated twice").format(r.idx, r.reference_name))
			seen.add((r.reference_doctype, r.reference_name))
			inv = frappe.db.get_value(r.reference_doctype, r.reference_name,
				["docstatus", "company", "currency", "posting_date", "due_date", "grand_total", "outstanding_amount",
				 "debit_to" if expected == "Sales Invoice" else "credit_to",
				 "customer" if expected == "Sales Invoice" else "supplier"], as_dict=True)
			if not inv or inv.docstatus != 1:
				frappe.throw(_("Row {0}: {1} {2} is not submitted").format(r.idx, _(r.reference_doctype), r.reference_name))
			if inv.company != self.company:
				frappe.throw(_("Row {0}: invoice belongs to another company").format(r.idx))
			if (inv.get("customer") or inv.get("supplier")) != self.party:
				frappe.throw(_("Row {0}: invoice {1} does not belong to {2}").format(r.idx, r.reference_name, self.party))
			if inv.currency != self.currency:
				frappe.throw(_("Row {0}: invoice currency {1} differs from cheque currency {2}").format(r.idx, inv.currency, self.currency))
			r.account = inv.get("debit_to") or inv.get("credit_to")
			r.posting_date, r.due_date, r.invoice_amount, r.currency = inv.posting_date, inv.due_date, inv.grand_total, self.currency
			r.allocated_amount = flt(r.allocated_amount, 2)
			if r.allocated_amount <= 0:
				frappe.throw(_("Row {0}: Allocated Amount must be greater than zero").format(r.idx))
			if not self.party_settled:
				available = invoice_available_outstanding(r.reference_doctype, r.reference_name, exclude_cheque=self.name)
				r.outstanding_amount = available
				if r.allocated_amount - available > 0.009:
					frappe.throw(_("Row {0}: allocation {1} exceeds the available outstanding {2} of {3} (after other open cheques).").format(
						r.idx, frappe.format(r.allocated_amount, {"fieldtype": "Currency"}),
						frappe.format(available, {"fieldtype": "Currency"}), r.reference_name), title=_("Over Allocation"))
			total += r.allocated_amount
		if total - flt(self.cheque_amount) > 0.009:
			frappe.throw(_("Total allocated amount {0} exceeds the cheque amount {1}").format(total, self.cheque_amount),
				title=_("Over Allocation"))
		self.allocated_amount = flt(total, 2)
		self.unallocated_amount = flt(flt(self.cheque_amount) - total, 2)

	def validate_bank_account(self):
		if self.company_bank_account:
			check_bank_account_allowed(self.company_bank_account)
			ba = frappe.db.get_value("Bank Account", self.company_bank_account, ["company", "account", "bank", "is_company_account"], as_dict=True)
			if ba and ba.company and ba.company != self.company:
				frappe.throw(_("Bank Account {0} belongs to another company").format(self.company_bank_account))
			if ba:
				self.bank_gl_account = ba.account
				if self.transaction_type == ISSUED and not self.bank:
					self.bank = ba.bank
		if self.transaction_type == ISSUED and self.docstatus == 1 and not self.company_bank_account:
			frappe.throw(_("Please select the issuing Company Bank Account"))

	# ------------------------------------------------------------ submit / cancel
	def before_submit(self):
		validate_approval(self)
		if self.transaction_type == ISSUED and not self.company_bank_account:
			frappe.throw(_("Please select the issuing Company Bank Account"))
		self.accounting_method = METHOD_MEMO if self.purpose == "Security Cheque" else (get_settings().accounting_method or METHOD_MEMO)
		now = now_datetime()
		if self.transaction_type == RECEIVED:
			self.received_by = self.received_by or frappe.session.user
			self.received_on = self.received_on or now
		else:
			self.issued_by = self.issued_by or frappe.session.user
		self.current_custodian = self.current_custodian or frappe.session.user

	def on_submit(self):
		old = self.status
		new = RECEIVED if self.transaction_type == RECEIVED else ISSUED
		je = accounting.post_receipt(self)
		set_status(self, new, "Received" if new == RECEIVED else "Issued", journal_entry=je,
			remarks=_("Accounting method: {0}").format(self.accounting_method), validate=False)
		if self.original_cheque:
			log_event(self, "Created as Replacement", None, new, remarks=_("Replaces {0}").format(self.original_cheque))

	def before_cancel(self):
		validate_cancel_permission(self)
		settings = get_settings()
		if self.status not in CANCELLABLE and not self.flags.get("from_replacement_cancel"):
			frappe.throw(_("A cheque in status {0} cannot be cancelled. Use Return, Replacement or cancel the downstream document first.").format(
				_(self.status)))
		if cint(settings.require_cancellation_remarks) and not (self.cancellation_remarks or "").strip():
			frappe.throw(_("Please enter Cancellation Remarks before cancelling."), title=_("Remarks Required"))
		self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry", "Journal Entry", "PDC Event", "PDC Reminder Log",
			"Cheque Replacement")

	def on_cancel(self):
		entries = frappe.get_all("Journal Entry", filters={"pdc_cheque": self.name, "docstatus": 1}, pluck="name",
			order_by="creation desc")
		accounting.cancel_entries(entries)
		self.db_set({"party_settled": 0, "gl_position_account": None, "gl_position_amount": 0})
		set_status(self, "Cancelled", "Cancelled", remarks=self.cancellation_remarks, validate=False)

	# ------------------------------------------------------------ actions
	def approve(self):
		check_action("Approve")
		if self.docstatus != 0:
			frappe.throw(_("Only draft cheques can be approved"))
		if self.owner == frappe.session.user and self.flags.get("enforce_maker_checker"):
			frappe.throw(_("The maker cannot approve their own cheque"))
		self.db_set({"approved_by": frappe.session.user, "approved_on": now_datetime()})
		set_status(self, "Approved", "Approved")

	def transfer_custody(self, handed_over_to, location=None, custodian=None, remarks=None):
		check_action("Custody Transfer")
		if self.docstatus != 1 or self.transaction_type != RECEIVED or self.status not in ("Received", "In Custody", "Expired"):
			frappe.throw(_("Custody can be transferred only for received cheques that are in hand"))
		new_status = "In Custody" if self.status != "Expired" else "Expired"
		set_status(self, new_status, "Custody Transfer", remarks=remarks, update={
			"handed_over_to": handed_over_to, "handover_date": now_datetime(), "custody_remarks": remarks,
			"current_location": location or self.current_location, "current_custodian": custodian or self.current_custodian,
		})

	def mark_delivered(self, delivered_to, delivery_date=None, acknowledged=0, attachment=None, remarks=None):
		check_action("Delivery")
		if self.docstatus != 1 or self.transaction_type != ISSUED or self.status not in ("Issued", "Delivered"):
			frappe.throw(_("Only issued cheques can be marked delivered"))
		set_status(self, "Delivered", "Delivered", remarks=remarks, update={
			"delivered_to": delivered_to, "delivery_date": delivery_date or nowdate(),
			"recipient_acknowledged": cint(acknowledged), "acknowledgement_attachment": attachment,
			"current_location": "Supplier" if self.party_type == "Supplier" else "Other",
		})

	def mark_presented(self, presented_on=None, remarks=None):
		check_action("Clear")
		if self.docstatus != 1 or self.transaction_type != ISSUED or self.status not in ("Issued", "Delivered"):
			frappe.throw(_("Only issued or delivered cheques can be marked as presented"))
		date = presented_on or nowdate()
		je = accounting.post_presentation(self, date)
		set_status(self, "Presented", "Presented", journal_entry=je, remarks=remarks, update={"presented_on": date})


def get_list_context(context=None):
	return context
