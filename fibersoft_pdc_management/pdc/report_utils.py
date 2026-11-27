"""Shared, permission-aware query helpers for PDC reports."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

T = "`tabPost Dated Cheque`"


def check_access():
	if not frappe.has_permission("Post Dated Cheque", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def conditions(filters, date_field="posting_date", use_dates=True, use_status=True, tt=None, docstatus="= 1"):
	"""SQL conditions on `tabPost Dated Cheque` (no alias) + permission match conditions."""
	f = frappe._dict(filters or {})
	params = {}
	conds = [f"{T}.docstatus {docstatus}"]
	if f.get("company"):
		conds.append(f"{T}.company = %(company)s")
		params["company"] = f.company
	tt = tt or f.get("transaction_type")
	if tt:
		conds.append(f"{T}.transaction_type = %(tt)s")
		params["tt"] = tt
	if use_dates and f.get("from_date"):
		field = {"Cheque Date": "cheque_date", "Maturity Date": "maturity_date"}.get(f.get("date_based_on"), date_field)
		conds.append(f"{T}.{field} >= %(from_date)s")
		params["from_date"] = getdate(f.from_date)
	if use_dates and f.get("to_date"):
		field = {"Cheque Date": "cheque_date", "Maturity Date": "maturity_date"}.get(f.get("date_based_on"), date_field)
		conds.append(f"{T}.{field} <= %(to_date)s")
		params["to_date"] = getdate(f.to_date)
	if f.get("party_type"):
		conds.append(f"{T}.party_type = %(party_type)s")
		params["party_type"] = f.party_type
	if f.get("party"):
		party = f.party if isinstance(f.party, list) else [f.party]
		conds.append(f"{T}.party in %(party)s")
		params["party"] = party
	if f.get("customer"):
		conds.append(f"{T}.party_type = 'Customer' and {T}.party = %(customer)s")
		params["customer"] = f.customer
	if f.get("supplier"):
		conds.append(f"{T}.party_type = 'Supplier' and {T}.party = %(supplier)s")
		params["supplier"] = f.supplier
	if f.get("bank"):
		conds.append(f"{T}.bank = %(bank)s")
		params["bank"] = f.bank
	if f.get("company_bank_account"):
		conds.append(f"{T}.company_bank_account = %(cba)s")
		params["cba"] = f.company_bank_account
	if f.get("currency"):
		conds.append(f"{T}.currency = %(currency)s")
		params["currency"] = f.currency
	if use_status and f.get("status"):
		st = f.status if isinstance(f.status, list) else [f.status]
		conds.append(f"{T}.status in %(status)s")
		params["status"] = st
	match = frappe.build_match_conditions("Post Dated Cheque")
	if match:
		conds.append(f"({match})")
	return " and ".join(conds), params


def company_currency(filters):
	if filters.get("company"):
		return frappe.get_cached_value("Company", filters.get("company"), "default_currency")
	return frappe.defaults.get_global_default("currency")


def col(label, fieldname, fieldtype="Data", width=120, options=None, **kw):
	c = {"label": _(label), "fieldname": fieldname, "fieldtype": fieldtype, "width": width}
	if options:
		c["options"] = options
	c.update(kw)
	return c


def money_col(label, fieldname, width=130):
	return col(label, fieldname, "Currency", width, options="currency")


def summary(items):
	"""items: list of (label, value, indicator, datatype)."""
	out = []
	for label, value, indicator, *rest in items:
		out.append({"label": _(label), "value": value, "indicator": indicator,
			"datatype": rest[0] if rest else "Currency", "currency": rest[1] if len(rest) > 1 else None})
	return out


def today():
	return getdate(nowdate())


def bucket_of(days, buckets):
	for label, lo, hi in buckets:
		if lo <= days <= hi:
			return label
	return buckets[-1][0]
