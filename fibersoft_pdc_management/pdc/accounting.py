"""Accounting engine for Post Dated Cheques.

Every ledger impact is a standard, submitted Journal Entry tagged with the cheque
(`pdc_cheque`), the lifecycle event (`pdc_event`) and the PDC document that caused it.
Nothing is ever edited or deleted: undoing an event is either a standard cancellation of
its own entry (when the PDC document itself is cancelled) or a new mirror entry
(dishonour / return / replacement), posted on the date of that event.

Ledger "position" of a cheque = the account that currently holds its value
(PDC Received, PDC Payable, Cheques Clearing) — derived from its live entries.
"""

import frappe
from frappe import _
from frappe.utils import flt, cint, getdate

from fibersoft_pdc_management.pdc.constants import (
	RECEIVED, ISSUED, METHOD_MEMO, METHOD_CLEARING, METHOD_ADVANCED, POSITION_EVENTS,
)
from fibersoft_pdc_management.pdc.utils import (
	get_pdc_accounts, require_account, get_accounting_method, company_currency, get_settings,
)

INVOICE_TYPES = ("Sales Invoice", "Purchase Invoice")
TOL = 0.005


class EntryBuilder:
	"""Builds a balanced multi-currency Journal Entry for one cheque event."""

	def __init__(self, cheque, posting_date, event, reference=None, rate=None):
		self.cheque = cheque
		self.company = cheque.company
		self.company_ccy = company_currency(cheque.company)
		self.posting_date = posting_date
		self.event = event
		self.reference = reference
		self.rate = flt(rate or cheque.exchange_rate or 1, 9)
		if cheque.currency == self.company_ccy:
			self.rate = 1.0
		self.accounts = get_pdc_accounts(cheque.company, cheque.currency)
		self.rows = []

	# -- rows
	def add(self, account, debit=0.0, credit=0.0, party_type=None, party=None, reference_type=None,
			reference_name=None, is_advance="No", rate=None, cost_center=None):
		"""Amounts are given in cheque currency and converted to the account currency."""
		if not account or (flt(debit, 2) == 0 and flt(credit, 2) == 0):
			return
		acc = frappe.get_cached_value("Account", account, ["account_currency", "account_type", "root_type", "company"], as_dict=True)
		if not acc:
			frappe.throw(_("Account {0} not found").format(account))
		if acc.company != self.company:
			frappe.throw(_("Account {0} does not belong to company {1}").format(account, self.company))
		rate = flt(rate or self.rate, 9)
		if self.cheque.currency == self.company_ccy:
			rate = 1.0
		acc_ccy = acc.account_currency or self.company_ccy
		if acc_ccy == self.cheque.currency:
			factor, ex = 1.0, (1.0 if acc_ccy == self.company_ccy else rate)
		elif acc_ccy == self.company_ccy:
			factor, ex = rate, 1.0
		else:
			frappe.throw(_("Account {0} is in {1}; cheque {2} is in {3}. Use an account in {3} or {4}.").format(
				account, acc_ccy, self.cheque.name, self.cheque.currency, self.company_ccy))
		if reference_type in INVOICE_TYPES and acc_ccy != self.company_ccy:
			ex = flt(frappe.db.get_value(reference_type, reference_name, "conversion_rate"), 9) or ex
		if acc.root_type in ("Income", "Expense") and not cost_center:
			cost_center = self.accounts.cost_center
		self.rows.append(frappe._dict({
			"account": account,
			"account_currency": acc_ccy,
			"exchange_rate": ex,
			"debit_in_account_currency": flt(flt(debit) * factor, 2),
			"credit_in_account_currency": flt(flt(credit) * factor, 2),
			"party_type": party_type if party else None,
			"party": party,
			"reference_type": reference_type if reference_name else None,
			"reference_name": reference_name,
			"is_advance": is_advance or "No",
			"cost_center": cost_center or self.accounts.cost_center,
		}))

	def add_raw(self, row):
		if flt(row.get("debit_in_account_currency"), 2) == 0 and flt(row.get("credit_in_account_currency"), 2) == 0:
			return
		self.rows.append(frappe._dict(row))

	def add_party(self, direction, amount, rate=None):
		"""Settle (direction='credit' for received, 'debit' for issued) the party side,
		invoice-wise according to the cheque allocations, remainder as advance."""
		ch = self.cheque
		amount = flt(amount, 2)
		if ch.party_type == "Other" or not ch.party:
			if not ch.party_account:
				frappe.throw(_("Please set the Party / Counter Account on cheque {0}").format(ch.name))
			self.add(ch.party_account, **{direction: amount}, rate=rate)
			return
		party_account = ch.party_account
		allocated = 0.0
		for a in ch.get("allocations") or []:
			amt = flt(a.allocated_amount, 2)
			if amt <= 0:
				continue
			self.add(a.account or party_account, **{direction: amt}, party_type=ch.party_type, party=ch.party,
				reference_type=a.reference_doctype, reference_name=a.reference_name, rate=rate)
			allocated += amt
		rest = flt(amount - allocated, 2)
		if rest > 0:
			if not party_account:
				frappe.throw(_("Party account could not be determined for {0} {1}").format(ch.party_type, ch.party))
			self.add(party_account, **{direction: rest}, party_type=ch.party_type, party=ch.party,
				is_advance="Yes", rate=rate)

	# -- balancing and posting
	def _base(self, row):
		ex = flt(row.exchange_rate, 9) or 1
		return flt(flt(row.debit_in_account_currency) * ex, 2), flt(flt(row.credit_in_account_currency) * ex, 2)

	def balance(self):
		dr = cr = 0.0
		for r in self.rows:
			d, c = self._base(r)
			dr += d
			cr += c
		diff = flt(dr - cr, 2)
		if abs(diff) < TOL:
			return
		company = frappe.get_cached_doc("Company", self.company)
		account = company.exchange_gain_loss_account if abs(diff) >= 1 else (company.round_off_account or company.exchange_gain_loss_account)
		if not account:
			frappe.throw(_("Please set Exchange Gain / Loss Account in Company {0}").format(self.company))
		self.rows.append(frappe._dict({
			"account": account, "account_currency": self.company_ccy, "exchange_rate": 1,
			"debit_in_account_currency": abs(diff) if diff < 0 else 0,
			"credit_in_account_currency": diff if diff > 0 else 0,
			"cost_center": company.round_off_cost_center or self.accounts.cost_center or company.cost_center,
			"is_advance": "No",
		}))

	def submit(self, remark=None, clearance_date=None, reversal_of=None):
		if not self.rows:
			return None
		self.balance()
		ch = self.cheque
		types = {frappe.get_cached_value("Account", r.account, "account_type") for r in self.rows}
		voucher_type = "Bank Entry" if "Bank" in types else ("Cash Entry" if "Cash" in types else "Journal Entry")
		je = frappe.new_doc("Journal Entry")
		je.update({
			"company": self.company,
			"posting_date": self.posting_date,
			"voucher_type": voucher_type,
			"cheque_no": ch.cheque_no,
			"cheque_date": ch.cheque_date,
			"multi_currency": 1 if any(r.account_currency != self.company_ccy for r in self.rows) else 0,
			"user_remark": remark or _("PDC {0}: {1} — cheque {2} of {3}").format(self.event, ch.name, ch.cheque_no, ch.party_name or ch.party or ""),
			"pdc_cheque": ch.name,
			"pdc_event": self.event,
			"pdc_reference_doctype": self.reference.doctype if self.reference else ch.doctype,
			"pdc_reference_name": self.reference.name if self.reference else ch.name,
			"pdc_reversal_of": ",".join(reversal_of) if reversal_of else None,
		})
		if ch.party and ch.party_type != "Other":
			je.pay_to_recd_from = ch.party_name or ch.party
		for r in self.rows:
			je.append("accounts", {k: v for k, v in r.items() if v is not None})
		je.flags.ignore_permissions = True
		je.flags.pdc_internal = True
		je.insert()
		je.submit()
		if clearance_date:
			je.db_set("clearance_date", clearance_date, update_modified=False)
		return je.name


# ------------------------------------------------------------------ helpers
def method_of(cheque):
	return get_accounting_method(cheque)


def live_entries(cheque_name, events=POSITION_EVENTS):
	return frappe.get_all("Journal Entry", filters={
		"pdc_cheque": cheque_name, "docstatus": 1, "pdc_event": ["in", list(events)], "pdc_reversed": 0,
	}, pluck="name", order_by="posting_date asc, creation asc")


def existing_entry(cheque_name, event, reference_name):
	return frappe.db.get_value("Journal Entry", {
		"pdc_cheque": cheque_name, "pdc_event": event, "pdc_reference_name": reference_name, "docstatus": 1,
	}, "name")


def recompute_position(cheque):
	"""Derive ledger position from the live entries of the cheque (single source of truth)."""
	entries = live_entries(cheque.name)
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	holding = {a for a in (accs.pdc_received_account, accs.pdc_issued_account, accs.pdc_clearing_account) if a}
	position, amount = None, 0.0
	if entries and holding:
		rows = frappe.get_all("Journal Entry Account", filters={"parent": ["in", entries], "account": ["in", list(holding)]},
			fields=["account", "account_currency", "exchange_rate", "debit_in_account_currency", "credit_in_account_currency"])
		net = {}
		for r in rows:
			net.setdefault(r.account, [0.0, r.account_currency, r.exchange_rate])
			net[r.account][0] += flt(r.debit_in_account_currency) - flt(r.credit_in_account_currency)
		for acc, (val, ccy, ex) in net.items():
			if abs(val) >= TOL:
				position = acc
				amount = abs(val) if ccy == cheque.currency else abs(val) / (flt(cheque.exchange_rate) or 1)
	cheque.db_set({
		"gl_position_account": position,
		"gl_position_amount": flt(amount, 2),
		"party_settled": 1 if entries else 0,
	}, update_modified=False)


# ------------------------------------------------------------------ lifecycle postings
def post_receipt(cheque):
	"""On submit of the cheque.  Memo method / security cheques: nothing posted."""
	method = method_of(cheque)
	if method == METHOD_MEMO:
		return None
	if existing_entry(cheque.name, "Receipt" if cheque.transaction_type == RECEIVED else "Issue", cheque.name):
		return None
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	if cheque.transaction_type == RECEIVED:
		b = EntryBuilder(cheque, cheque.posting_date, "Receipt")
		b.add(require_account(accs, "pdc_received_account", cheque.company), debit=cheque.cheque_amount)
		b.add_party("credit", cheque.cheque_amount)
	else:
		b = EntryBuilder(cheque, cheque.posting_date, "Issue")
		b.add_party("debit", cheque.cheque_amount)
		b.add(require_account(accs, "pdc_issued_account", cheque.company), credit=cheque.cheque_amount)
	name = b.submit()
	recompute_position(cheque)
	return name


def post_deposit(cheque, deposit):
	"""Advanced workflow only: PDC Received -> Cheques Clearing."""
	if method_of(cheque) != METHOD_ADVANCED or cheque.transaction_type != RECEIVED:
		return None
	if existing_entry(cheque.name, "Deposit", deposit.name):
		return None
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	src = cheque.gl_position_account or require_account(accs, "pdc_received_account", cheque.company)
	b = EntryBuilder(cheque, deposit.deposit_date, "Deposit", deposit)
	b.add(require_account(accs, "pdc_clearing_account", cheque.company), debit=cheque.cheque_amount)
	b.add(src, credit=cheque.cheque_amount)
	name = b.submit()
	recompute_position(cheque)
	return name


def post_presentation(cheque, posting_date):
	"""Advanced workflow only, issued cheques: PDC Payable -> Cheques Clearing."""
	if method_of(cheque) != METHOD_ADVANCED or cheque.transaction_type != ISSUED:
		return None
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	src = cheque.gl_position_account or require_account(accs, "pdc_issued_account", cheque.company)
	b = EntryBuilder(cheque, posting_date, "Presentation")
	b.add(src, debit=cheque.cheque_amount)
	b.add(require_account(accs, "pdc_clearing_account", cheque.company), credit=cheque.cheque_amount)
	name = b.submit()
	recompute_position(cheque)
	return name


def post_clearance(cheque, item, clearance):
	"""Actual bank realization / clearance."""
	if existing_entry(cheque.name, "Clearance", clearance.name):
		frappe.throw(_("Clearance entry already exists for cheque {0}").format(cheque.name))
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	bank = clearance.bank_gl_account or frappe.db.get_value("Bank Account", clearance.bank_account, "account")
	if not bank:
		frappe.throw(_("Bank Account {0} has no ledger account").format(clearance.bank_account))
	rate = flt(item.exchange_rate) or flt(cheque.exchange_rate) or 1
	b = EntryBuilder(cheque, clearance.clearance_date, "Clearance", clearance, rate=rate)
	position = cheque.gl_position_account
	amount = flt(cheque.cheque_amount, 2)
	charges = flt(item.bank_charges, 2)
	wht = flt(item.withholding_tax, 2)
	if cheque.transaction_type == RECEIVED:
		b.add(bank, debit=item.realized_amount)
		if charges:
			b.add(require_account(accs, "bank_charges_account", cheque.company), debit=charges)
		if wht:
			b.add(require_account(accs, "withholding_tax_account", cheque.company), debit=wht)
		if position:
			b.add(position, credit=amount, rate=cheque.exchange_rate)
		else:
			b.add_party("credit", amount)
	else:
		if position:
			b.add(position, debit=amount, rate=cheque.exchange_rate)
		else:
			b.add_party("debit", amount)
		b.add(bank, credit=item.realized_amount)
		if charges:
			b.add(require_account(accs, "bank_charges_account", cheque.company), debit=charges)
			b.add(bank, credit=charges)
	name = b.submit(clearance_date=clearance.clearance_date)
	recompute_position(cheque)
	return name


def reverse_cheque(cheque, posting_date, event, reference, dishonour=False):
	"""Mirror every live position entry of the cheque in ONE new entry dated `posting_date`.
	Restores the party balance exactly against the original invoice references."""
	entries = live_entries(cheque.name)
	if not entries:
		recompute_position(cheque)
		return None
	rows = frappe.get_all("Journal Entry Account", filters={"parent": ["in", entries]}, fields=[
		"account", "account_currency", "exchange_rate", "party_type", "party", "reference_type", "reference_name",
		"cost_center", "debit_in_account_currency", "credit_in_account_currency"])
	agg = {}
	for r in rows:
		key = (r.account, r.party_type or None, r.party or None, r.reference_type or None, r.reference_name or None,
			r.cost_center or None, flt(r.exchange_rate, 9), r.account_currency)
		agg[key] = agg.get(key, 0.0) + flt(r.credit_in_account_currency) - flt(r.debit_in_account_currency)

	settings = get_settings()
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	use_dishonour_acc = dishonour and not cint(settings.reopen_invoices_on_dishonour) and accs.dishonoured_cheque_account

	b = EntryBuilder(cheque, posting_date, "Reversal", reference)
	for (account, ptype, party, rtype, rname, cc, ex, accy), net in agg.items():
		net = flt(net, 2)
		if abs(net) < TOL:
			continue
		if use_dishonour_acc and ptype and party:
			account, rtype, rname = accs.dishonoured_cheque_account, None, None
		b.add_raw({
			"account": account, "account_currency": accy, "exchange_rate": ex or 1,
			"debit_in_account_currency": net if net > 0 else 0,
			"credit_in_account_currency": -net if net < 0 else 0,
			"party_type": ptype, "party": party,
			"reference_type": rtype if rname else None, "reference_name": rname,
			"cost_center": cc, "is_advance": "No",
		})
	name = b.submit(remark=_("PDC reversal ({0}) of cheque {1} — mirrors {2}").format(event, cheque.cheque_no,", ".join(entries)),
		reversal_of=entries)
	for e in entries:
		frappe.db.set_value("Journal Entry", e, "pdc_reversed", 1, update_modified=False)
	if name:
		_reconcile_advances(cheque, name, entries)
	recompute_position(cheque)
	return name


def _reconcile_advances(cheque, reversal_je, original_entries):
	"""Knock off un-allocated advance rows of the original entries against the reversal,
	using the standard reconciliation mechanism, so no stale open items remain."""
	if not cheque.party or cheque.party_type not in ("Customer", "Supplier"):
		return
	try:
		from erpnext.accounts.utils import reconcile_against_document
	except Exception:
		return
	adv_rows = frappe.get_all("Journal Entry Account", filters={
		"parent": ["in", original_entries], "party_type": cheque.party_type, "party": cheque.party,
		"is_advance": "Yes", "docstatus": 1, "reference_name": ["in", ["", None]]},
		fields=["name", "parent", "account", "debit_in_account_currency", "credit_in_account_currency", "exchange_rate"])
	if not adv_rows:
		return
	rev_rows = frappe.get_all("Journal Entry Account", filters={"parent": reversal_je, "party": cheque.party,
		"reference_name": ["in", ["", None]]}, fields=["account"])
	if not rev_rows:
		return
	dr_or_cr = "credit_in_account_currency" if cheque.party_type == "Customer" else "debit_in_account_currency"
	args = []
	for r in adv_rows:
		amt = flt(r.get(dr_or_cr))
		if amt <= 0:
			continue
		args.append(frappe._dict({
			"voucher_type": "Journal Entry", "voucher_no": r.parent, "voucher_detail_no": r.name,
			"against_voucher_type": "Journal Entry", "against_voucher": reversal_je,
			"account": r.account, "party_type": cheque.party_type, "party": cheque.party,
			"is_advance": "Yes", "dr_or_cr": dr_or_cr, "unreconciled_amount": amt, "unadjusted_amount": amt,
			"allocated_amount": amt, "grand_total": amt, "outstanding_amount": amt,
			"exchange_rate": r.exchange_rate, "difference_amount": 0, "difference_account": None,
		}))
	if not args:
		return
	try:
		sp = "pdc_reconcile"
		frappe.db.savepoint(sp)
		reconcile_against_document(args)
	except Exception:
		frappe.db.rollback(save_point=sp)
		frappe.log_error(title=f"PDC advance reconciliation skipped for {cheque.name}")


def post_dishonour_charges(cheque, dishonour):
	charges = flt(dishonour.bank_charges, 2)
	if not charges:
		return None
	bank = dishonour.bank_gl_account or (dishonour.bank_account and frappe.db.get_value("Bank Account", dishonour.bank_account, "account"))
	if not bank:
		frappe.throw(_("Please select the Bank Account that was debited with the dishonour charges."))
	accs = get_pdc_accounts(cheque.company, cheque.currency)
	b = EntryBuilder(cheque, dishonour.dishonour_date, "Dishonour Charges", dishonour)
	if cint(dishonour.charges_recoverable_from_party) and cheque.party and cheque.party_type != "Other":
		b.add(cheque.party_account, debit=charges, party_type=cheque.party_type, party=cheque.party)
	else:
		b.add(require_account(accs, "bank_charges_account", cheque.company), debit=charges)
	b.add(bank, credit=charges)
	return b.submit()


def cancel_entries(names):
	"""Standard cancellation of entries created by a PDC document that is itself being cancelled."""
	for name in names or []:
		if not name:
			continue
		je = frappe.get_doc("Journal Entry", name)
		if je.docstatus != 1:
			continue
		reversal_of = [x for x in (je.get("pdc_reversal_of") or "").split(",") if x]
		je.flags.ignore_permissions = True
		je.flags.pdc_internal = True
		je.cancel()
		for e in reversal_of:
			frappe.db.set_value("Journal Entry", e, "pdc_reversed", 0, update_modified=False)


def entries_for_reference(cheque_name, reference_name):
	return frappe.get_all("Journal Entry", filters={"pdc_cheque": cheque_name, "pdc_reference_name": reference_name,
		"docstatus": 1}, pluck="name", order_by="creation desc")
