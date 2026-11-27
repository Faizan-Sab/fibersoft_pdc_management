"""Whitelisted endpoints used by the PDC forms."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from fibersoft_pdc_management.pdc.constants import (
	OPEN_STATUSES, RECEIVED, ISSUED, OVERDUE_STATUSES, STATUS_COLORS, DEPOSITABLE, CLEARABLE,
)
from fibersoft_pdc_management.pdc.utils import (
	get_settings, get_party_account, get_party_name, check_action, get_allowed_bank_accounts, user_roles,
)

PDC = "Post Dated Cheque"


def _check_read():
	if not frappe.has_permission(PDC, "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def pending_allocations(reference_doctype, reference_name, exclude_cheque=None):
	"""Amount allocated to an invoice by live cheques whose ledger has NOT yet settled the
	invoice (memo method before realization, or drafts).  Prevents double allocation."""
	cond = ""
	params = {"rdt": reference_doctype, "rn": reference_name, "open": list(OPEN_STATUSES)}
	if exclude_cheque:
		cond = " and c.name != %(ex)s"
		params["ex"] = exclude_cheque
	val = frappe.db.sql(f"""
		select coalesce(sum(a.allocated_amount), 0)
		from `tabPDC Invoice Allocation` a join `tabPost Dated Cheque` c on c.name = a.parent
		where a.parenttype = 'Post Dated Cheque' and a.reference_doctype = %(rdt)s and a.reference_name = %(rn)s
			and c.docstatus = 1 and c.party_settled = 0 and c.status in %(open)s {cond}
	""", params)
	return flt(val[0][0]) if val else 0.0


def invoice_available_outstanding(reference_doctype, reference_name, exclude_cheque=None):
	outstanding = flt(frappe.db.get_value(reference_doctype, reference_name, "outstanding_amount"))
	return flt(outstanding - pending_allocations(reference_doctype, reference_name, exclude_cheque), 2)


@frappe.whitelist()
def get_outstanding_invoices(party_type, party, company, currency=None, cheque=None):
	_check_read()
	if party_type not in ("Customer", "Supplier"):
		return []
	dt = "Sales Invoice" if party_type == "Customer" else "Purchase Invoice"
	fld = "customer" if party_type == "Customer" else "supplier"
	filters = {fld: party, "company": company, "docstatus": 1, "outstanding_amount": [">", 0]}
	if currency:
		filters["currency"] = currency
	rows = frappe.get_all(dt, filters=filters, fields=["name", "posting_date", "due_date", "grand_total",
		"outstanding_amount", "currency", "debit_to" if dt == "Sales Invoice" else "credit_to"],
		order_by="due_date asc, posting_date asc", limit_page_length=500)
	out = []
	for r in rows:
		avail = invoice_available_outstanding(dt, r.name, exclude_cheque=cheque)
		if avail <= 0:
			continue
		out.append({
			"reference_doctype": dt, "reference_name": r.name, "posting_date": r.posting_date, "due_date": r.due_date,
			"invoice_amount": r.grand_total, "outstanding_amount": avail, "currency": r.currency,
			"account": r.get("debit_to") or r.get("credit_to"),
		})
	return out


@frappe.whitelist()
def get_party_details(party_type, party, company):
	_check_read()
	return {
		"party_name": get_party_name(party_type, party),
		"party_account": get_party_account(party_type, party, company),
		"currency": frappe.db.get_value(party_type, party, "default_currency") if party_type in ("Customer", "Supplier") else None,
	}


@frappe.whitelist()
def check_duplicate(company, transaction_type, cheque_no, bank=None, bank_account_no=None, company_bank_account=None, name=None):
	_check_read()
	filters = {"company": company, "transaction_type": transaction_type, "cheque_no": cheque_no, "docstatus": ["<", 2]}
	if name:
		filters["name"] = ["!=", name]
	rows = frappe.get_all(PDC, filters=filters, fields=["name", "status", "party_name", "bank", "bank_account_no",
		"company_bank_account", "cheque_amount"])
	exact = []
	for r in rows:
		if transaction_type == RECEIVED:
			if (r.bank or "") == (bank or "") and (not bank_account_no or not r.bank_account_no or r.bank_account_no == bank_account_no):
				exact.append(r)
		elif (r.company_bank_account or "") == (company_bank_account or ""):
			exact.append(r)
	return {"exact": exact, "similar": [r for r in rows if r not in exact]}


@frappe.whitelist()
def get_party_summary(party_type, party, company=None):
	"""Cheque history, exposure, dishonours and credit monitoring for a party."""
	_check_read()
	if not party or party_type == "Other":
		return {}
	cond = {"party_type": party_type, "party": party, "docstatus": 1}
	if company:
		cond["company"] = company
	rows = frappe.get_list(PDC, filters=cond, fields=["name", "status", "base_cheque_amount", "maturity_date",
		"dishonour_count", "cheque_no", "transaction_type", "posting_date"], limit_page_length=0, order_by="posting_date desc")
	today = getdate(nowdate())
	summary = {
		"total_count": len(rows), "total_amount": 0, "open_count": 0, "open_amount": 0, "realized_amount": 0,
		"dishonoured_count": 0, "dishonoured_amount": 0, "overdue_count": 0, "overdue_amount": 0,
		"upcoming_7_amount": 0, "recent": rows[:8],
	}
	for r in rows:
		amt = flt(r.base_cheque_amount)
		summary["total_amount"] += amt
		if r.status in OPEN_STATUSES:
			summary["open_count"] += 1
			summary["open_amount"] += amt
			if r.maturity_date and 0 <= (getdate(r.maturity_date) - today).days <= 7:
				summary["upcoming_7_amount"] += amt
		if r.status in ("Realized", "Cleared"):
			summary["realized_amount"] += amt
		if cint(r.dishonour_count):
			summary["dishonoured_count"] += cint(r.dishonour_count)
			summary["dishonoured_amount"] += amt
		if r.status in OVERDUE_STATUSES and r.maturity_date and getdate(r.maturity_date) < today:
			summary["overdue_count"] += 1
			summary["overdue_amount"] += amt
	# credit monitoring: invoice outstanding vs PDC coverage
	if party_type in ("Customer", "Supplier"):
		dt = "Sales Invoice" if party_type == "Customer" else "Purchase Invoice"
		f = {("customer" if party_type == "Customer" else "supplier"): party, "docstatus": 1}
		if company:
			f["company"] = company
		res = frappe.db.sql(f"""select sum(outstanding_amount * conversion_rate) as outstanding from `tab{dt}`
			where {"customer" if party_type == "Customer" else "supplier"} = %(p)s and docstatus = 1
			{"and company = %(c)s" if company else ""}""", {"p": party, "c": company}, as_dict=True) \
			if frappe.has_permission(dt, "read") else []
		outstanding = flt(res[0].outstanding) if res else 0
		summary["invoice_outstanding"] = outstanding
		summary["coverage_percent"] = flt(summary["open_amount"] / outstanding * 100, 1) if outstanding else 0
	from fibersoft_pdc_management.pdc.risk import party_risk_flags
	summary["risk_flags"] = party_risk_flags(summary)
	return summary


@frappe.whitelist()
def get_cheque_timeline(cheque):
	_check_read()
	doc = frappe.get_doc(PDC, cheque)
	doc.check_permission("read")
	events = frappe.get_all("PDC Event", filters={"cheque": cheque}, fields=["event", "from_status", "to_status",
		"event_time", "user", "reference_doctype", "reference_name", "journal_entry", "amount", "remarks"],
		order_by="event_time asc, creation asc")
	entries = frappe.get_all("Journal Entry", filters={"pdc_cheque": cheque}, fields=["name", "pdc_event", "posting_date",
		"docstatus", "total_debit", "pdc_reversed"], order_by="creation asc")
	chain = get_replacement_chain(cheque)
	for e in events:
		e["user_name"] = frappe.utils.get_fullname(e.user)
		e["color"] = STATUS_COLORS.get(e.to_status, "grey")
	return {"events": events, "entries": entries, "chain": chain}


def get_replacement_chain(cheque):
	chain = []
	seen = set()
	cur = cheque
	while cur and cur not in seen:  # walk back to the root
		seen.add(cur)
		prev = frappe.db.get_value(PDC, cur, "original_cheque")
		if not prev:
			break
		cur = prev
	root, seen = cur, set()
	cur = root
	while cur and cur not in seen:
		seen.add(cur)
		d = frappe.db.get_value(PDC, cur, ["name", "cheque_no", "cheque_amount", "status", "maturity_date", "replaced_by"], as_dict=True)
		if not d:
			break
		chain.append(d)
		cur = d.replaced_by
	return chain if len(chain) > 1 else []


# ------------------------------------------------------------------ actions
def _get(cheque):
	doc = frappe.get_doc(PDC, cheque)
	doc.check_permission("read")
	return doc


@frappe.whitelist()
def approve(doctype, name):
	if doctype not in ("Post Dated Cheque", "Cheque Deposit", "Cheque Clearance", "Dishonoured Cheque"):
		frappe.throw(_("Invalid document type"))
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	if doctype == PDC:
		doc.approve()
	else:
		check_action("Approve")
		if doc.docstatus != 0:
			frappe.throw(_("Only draft documents can be approved"))
		doc.db_set({"approved_by": frappe.session.user, "approved_on": frappe.utils.now_datetime()})
		doc.add_comment("Info", _("Approved by {0}").format(frappe.utils.get_fullname()))
	return True


@frappe.whitelist()
def transfer_custody(cheque, handed_over_to, location=None, custodian=None, remarks=None):
	_get(cheque).transfer_custody(handed_over_to, location, custodian, remarks)
	return True


@frappe.whitelist()
def mark_delivered(cheque, delivered_to, delivery_date=None, acknowledged=0, attachment=None, remarks=None):
	_get(cheque).mark_delivered(delivered_to, delivery_date, acknowledged, attachment, remarks)
	return True


@frappe.whitelist()
def mark_presented(cheque, presented_on=None, remarks=None):
	_get(cheque).mark_presented(presented_on, remarks)
	return True


@frappe.whitelist()
def cancel_cheque(cheque, remarks):
	doc = frappe.get_doc(PDC, cheque)
	doc.check_permission("cancel")
	doc.db_set("cancellation_remarks", remarks)
	doc.cancellation_remarks = remarks
	doc.cancel()
	return True


@frappe.whitelist()
def make_document(source, target):
	"""Create a downstream document (deposit / clearance / dishonour / return / replacement) from a cheque."""
	doc = _get(source)
	mapping = {
		"Cheque Deposit": _make_deposit, "Cheque Clearance": _make_clearance, "Dishonoured Cheque": _make_dishonour,
		"Cheque Return": _make_return, "Cheque Replacement": _make_replacement,
	}
	if target not in mapping:
		frappe.throw(_("Invalid target"))
	return mapping[target](doc).as_dict()


def _mapped(source_name, fn):
	doc = _get(source_name)
	return fn(doc)


@frappe.whitelist()
def make_deposit(source_name, target_doc=None):
	return _mapped(source_name, _make_deposit)


@frappe.whitelist()
def make_clearance(source_name, target_doc=None):
	return _mapped(source_name, _make_clearance)


@frappe.whitelist()
def make_dishonour(source_name, target_doc=None):
	return _mapped(source_name, _make_dishonour)


@frappe.whitelist()
def make_return(source_name, target_doc=None):
	return _mapped(source_name, _make_return)


@frappe.whitelist()
def make_replacement(source_name, target_doc=None):
	return _mapped(source_name, _make_replacement)


@frappe.whitelist()
def make_clearance_from_deposit(source_name, target_doc=None):
	dep = frappe.get_doc("Cheque Deposit", source_name)
	dep.check_permission("read")
	d = frappe.new_doc("Cheque Clearance")
	d.company, d.transaction_type, d.cheque_deposit, d.bank_account = dep.company, RECEIVED, dep.name, dep.bank_account
	for r in get_clearable_cheques(dep.company, RECEIVED, cheque_deposit=dep.name):
		d.append("items", r)
	return d


@frappe.whitelist()
def make_cheque_from_invoice(source_name, target_doc=None, doctype=None):
	doctype = doctype or (frappe.flags.args or {}).get("doctype") or \
		("Sales Invoice" if frappe.db.exists("Sales Invoice", source_name) else "Purchase Invoice")
	if doctype not in ("Sales Invoice", "Purchase Invoice"):
		frappe.throw(_("Invalid invoice type"))
	inv = frappe.get_doc(doctype, source_name)
	inv.check_permission("read")
	c = frappe.new_doc(PDC)
	is_sales = doctype == "Sales Invoice"
	c.transaction_type = RECEIVED if is_sales else ISSUED
	c.company, c.currency = inv.company, inv.currency
	c.party_type = "Customer" if is_sales else "Supplier"
	c.party = inv.customer if is_sales else inv.supplier
	c.party_name = inv.customer_name if is_sales else inv.supplier_name
	c.purpose = "Against Invoices"
	avail = invoice_available_outstanding(doctype, inv.name)
	c.cheque_amount = avail
	c.append("allocations", {"reference_doctype": doctype, "reference_name": inv.name, "posting_date": inv.posting_date,
		"due_date": inv.due_date, "invoice_amount": inv.grand_total, "outstanding_amount": avail, "allocated_amount": avail})
	if is_sales:
		c.sales_order = (inv.items[0].sales_order if inv.items else None)
	else:
		c.purchase_order = (inv.items[0].purchase_order if inv.items else None)
	return c


def _deposit_row(c):
	return {"cheque": c.name, "party_type": c.party_type, "party": c.party, "party_name": c.party_name,
		"cheque_no": c.cheque_no, "bank": c.bank, "cheque_date": c.cheque_date, "maturity_date": c.maturity_date,
		"currency": c.currency, "amount": c.cheque_amount, "base_amount": c.base_cheque_amount, "clearance_status": c.status}


def _make_deposit(c):
	d = frappe.new_doc("Cheque Deposit")
	d.company = c.company
	d.bank_account = c.company_bank_account or get_settings().default_bank_account
	d.append("cheques", _deposit_row(c))
	return d


def _clearance_row(c):
	return {"cheque": c.name, "party_type": c.party_type, "party": c.party, "party_name": c.party_name,
		"cheque_no": c.cheque_no, "currency": c.currency, "cheque_amount": c.cheque_amount,
		"exchange_rate": c.exchange_rate, "realized_amount": c.cheque_amount}


def _make_clearance(c):
	d = frappe.new_doc("Cheque Clearance")
	d.company = c.company
	d.transaction_type = c.transaction_type
	if c.transaction_type == ISSUED:
		d.bank_account = c.company_bank_account
	elif c.cheque_deposit:
		d.cheque_deposit = c.cheque_deposit
		d.bank_account = frappe.db.get_value("Cheque Deposit", c.cheque_deposit, "bank_account")
	d.append("items", _clearance_row(c))
	return d


def _make_dishonour(c):
	d = frappe.new_doc("Dishonoured Cheque")
	d.cheque = c.name
	for f in ("company", "transaction_type", "party_type", "party", "party_name", "cheque_no", "currency"):
		d.set(f, c.get(f))
	d.original_amount = c.cheque_amount
	d.bank_account = (frappe.db.get_value("Cheque Deposit", c.cheque_deposit, "bank_account") if c.cheque_deposit else None) or c.company_bank_account
	d.responsible_user = c.responsible_user
	return d


def _make_return(c):
	d = frappe.new_doc("Cheque Return")
	d.cheque = c.name
	for f in ("company", "transaction_type", "party_type", "party", "party_name", "cheque_no", "currency", "cheque_amount"):
		d.set(f, c.get(f))
	return d


def _make_replacement(c):
	d = frappe.new_doc("Cheque Replacement")
	d.original_cheque = c.name
	for f in ("company", "transaction_type", "party_type", "party", "party_name", "currency"):
		d.set(f, c.get(f))
	d.original_cheque_no, d.original_amount = c.cheque_no, c.cheque_amount
	d.new_bank, d.new_bank_branch, d.new_bank_account_no, d.new_account_title = c.bank, c.bank_branch, c.bank_account_no, c.account_title
	d.new_company_bank_account, d.new_amount, d.new_instrument_type = c.company_bank_account, c.cheque_amount, c.instrument_type
	d.replacement_reason = "Dishonoured" if c.status == "Dishonoured" else "Rescheduling / Date Change"
	return d


@frappe.whitelist()
def get_depositable_cheques(company, currency=None, maturity_upto=None, bank_account=None):
	_check_read()
	filters = {"company": company, "transaction_type": RECEIVED, "docstatus": 1, "status": ["in", list(DEPOSITABLE)]}
	if currency:
		filters["currency"] = currency
	if maturity_upto:
		filters["maturity_date"] = ["<=", maturity_upto]
	rows = frappe.get_list(PDC, filters=filters, fields=["name", "party_type", "party", "party_name", "cheque_no", "bank",
		"cheque_date", "maturity_date", "currency", "cheque_amount", "base_cheque_amount", "status", "company_bank_account"],
		order_by="maturity_date asc", limit_page_length=500)
	out = []
	for r in rows:
		r.amount, r.base_amount, r.clearance_status, r.cheque = r.cheque_amount, r.base_cheque_amount, r.status, r.name
		out.append(r)
	return out


@frappe.whitelist()
def get_clearable_cheques(company, transaction_type, cheque_deposit=None, bank_account=None):
	_check_read()
	filters = {"company": company, "transaction_type": transaction_type, "docstatus": 1,
		"status": ["in", list(CLEARABLE[transaction_type])]}
	if cheque_deposit:
		filters["cheque_deposit"] = cheque_deposit
	if transaction_type == ISSUED and bank_account:
		filters["company_bank_account"] = bank_account
	rows = frappe.get_list(PDC, filters=filters, fields=["name", "party_type", "party", "party_name", "cheque_no", "currency",
		"cheque_amount", "exchange_rate", "maturity_date"], order_by="maturity_date asc", limit_page_length=500)
	return [{"cheque": r.name, "party_type": r.party_type, "party": r.party, "party_name": r.party_name,
		"cheque_no": r.cheque_no, "currency": r.currency, "cheque_amount": r.cheque_amount,
		"exchange_rate": r.exchange_rate, "realized_amount": r.cheque_amount} for r in rows]


@frappe.whitelist()
def get_invoice_cheques(doctype, name):
	"""PDC allocations against a Sales / Purchase Invoice (shown on the invoice form)."""
	if not frappe.has_permission(PDC, "read"):
		return []
	return frappe.db.sql("""
		select c.name, c.cheque_no, c.status, c.maturity_date, c.cheque_amount, a.allocated_amount, c.currency
		from `tabPDC Invoice Allocation` a join `tabPost Dated Cheque` c on c.name = a.parent
		where a.reference_doctype = %s and a.reference_name = %s and c.docstatus = 1
		order by c.maturity_date
	""", (doctype, name), as_dict=True)


@frappe.whitelist()
def bank_account_query(doctype, txt, searchfield, start, page_len, filters):
	"""Bank Account picker honouring 'Restrict Bank Account Visibility'."""
	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
	conds = {"is_company_account": 1}
	if filters.get("company"):
		conds["company"] = filters["company"]
	settings = get_settings()
	if cint(settings.restrict_bank_account_visibility) and frappe.session.user != "Administrator" \
			and not ({"System Manager", "PDC Manager"} & user_roles()):
		conds["name"] = ["in", get_allowed_bank_accounts() or ["__none__"]]
	or_filters = {"name": ["like", f"%{txt}%"], "account_name": ["like", f"%{txt}%"], "bank": ["like", f"%{txt}%"]}
	return frappe.get_all("Bank Account", filters=conds, or_filters=or_filters, fields=["name", "bank", "account"],
		as_list=True, start=start, page_length=page_len)
