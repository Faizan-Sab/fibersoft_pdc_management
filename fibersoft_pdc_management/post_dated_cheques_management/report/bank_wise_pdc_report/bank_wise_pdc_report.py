import frappe
from frappe import _
from frappe.utils import flt

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, summary, company_currency

GROUPS = [
	("in_hand", "In Hand", ("Received", "In Custody", "Issued", "Delivered", "Approved")),
	("in_bank", "With Bank", ("Deposited", "Submitted for Clearance", "Presented")),
	("realized", "Realized / Cleared", ("Realized", "Cleared")),
	("dishonoured", "Dishonoured", ("Dishonoured",)),
	("returned", "Returned / Replaced", ("Returned", "Replaced")),
	("expired", "Expired", ("Expired",)),
	("cancelled", "Cancelled", ("Cancelled",)),
]


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, docstatus="in (1, 2)")
	field = "company_bank_account" if filters.get("bank_basis") == "Company Bank Account" else "bank"
	rows = frappe.db.sql(f"""select coalesce(nullif({field}, ''), %(ns)s) grp, transaction_type tt, status, count(*) cnt, sum(base_cheque_amount) amt
		from {T} where {cond} group by grp, tt, status""", dict(params, ns=_("Not set")), as_dict=True)
	ccy = company_currency(filters)
	data = {}
	for r in rows:
		key = (r.grp, r.tt)
		d = data.setdefault(key, frappe._dict(bank=r.grp, transaction_type=r.tt, total_count=0, total_amount=0, currency=ccy))
		for g, _label, sts in GROUPS:
			d.setdefault(g + "_count", 0)
			d.setdefault(g + "_amount", 0)
			if r.status in sts:
				d[g + "_count"] += r.cnt
				d[g + "_amount"] += flt(r.amt)
		if r.status != "Cancelled":
			d.total_count += r.cnt
			d.total_amount += flt(r.amt)
	out = sorted(data.values(), key=lambda d: -d.total_amount)
	ltype, lopt = ("Link", "Bank Account") if field == "company_bank_account" else ("Link", "Bank")
	columns = [col("Bank" if field == "bank" else "Company Bank Account", "bank", ltype, 180, lopt), col("Type", "transaction_type", width=80),
		col("Cheques", "total_count", "Int", 70), col("Total Amount", "total_amount", "Currency", 130, "currency")]
	for g, label, _s in GROUPS:
		columns += [col(label + " (No.)", g + "_count", "Int", 80), col(label, g + "_amount", "Currency", 130, "currency")]
	columns.append(col("Currency", "currency", "Link", 60, "Currency", hidden=1))
	chart = {"data": {"labels": [str(d.bank)[:20] for d in out[:10]], "datasets": [
		{"name": _(label), "values": [flt(d.get(g + "_amount")) for d in out[:10]]} for g, label, _s in GROUPS[:4]]},
		"type": "bar", "barOptions": {"stacked": 1}} if out else None
	rs = summary([("Banks", len({d.bank for d in out}), "blue", "Int"), ("Total", sum(d.total_amount for d in out), "blue", "Currency", ccy),
		("With Bank", sum(flt(d.in_bank_amount) for d in out), "orange", "Currency", ccy),
		("Dishonoured", sum(flt(d.dishonoured_amount) for d in out), "red", "Currency", ccy)])
	return columns, out, None, chart, rs
