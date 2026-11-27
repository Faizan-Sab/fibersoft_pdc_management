import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency

BUCKETS = [("not_matured", "Not Yet Matured", -100000, 0), ("b7", "1–7 Days", 1, 7), ("b15", "8–15 Days", 8, 15),
	("b30", "16–30 Days", 16, 30), ("b60", "31–60 Days", 31, 60), ("b90", "61–90 Days", 61, 90), ("b90p", "Above 90 Days", 91, 1000000)]
OPEN = ("Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired")


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	as_on = getdate(filters.get("as_on_date") or nowdate())
	cond, params = conditions(filters, use_dates=False, use_status=False)
	params["open"] = list(OPEN)
	rows = frappe.db.sql(f"""select name, transaction_type, party_type, party, party_name, cheque_no, maturity_date, currency,
			cheque_amount, base_cheque_amount, status
		from {T} where {cond} and status in %(open)s order by maturity_date""", params, as_dict=True)
	ccy = company_currency(filters)
	summary_view = (filters.get("view") or "Party Summary") == "Party Summary"
	groups = {}
	for r in rows:
		age = date_diff(as_on, r.maturity_date)
		r.age = age
		for key, label, lo, hi in BUCKETS:
			r[key] = flt(r.base_cheque_amount) if lo <= age <= hi else 0
		r.currency = ccy
		if summary_view:
			g = groups.setdefault((r.transaction_type, r.party_type, r.party), frappe._dict(transaction_type=r.transaction_type,
				party_type=r.party_type, party=r.party, party_name=r.party_name, cheques=0, total=0, currency=ccy, **{b[0]: 0 for b in BUCKETS}))
			g.cheques += 1
			g.total += flt(r.base_cheque_amount)
			for b in BUCKETS:
				g[b[0]] += r[b[0]]
	data = sorted(groups.values(), key=lambda g: -g.total) if summary_view else rows
	columns = [col("Type", "transaction_type", width=80), col("Party", "party", "Dynamic Link", 150, "party_type"),
		col("Party Name", "party_name", width=170)]
	if summary_view:
		columns += [col("Cheques", "cheques", "Int", 70), money_col("Total", "total")]
	else:
		columns += [col("Cheque ID", "name", "Link", 150, "Post Dated Cheque"), col("Cheque No", "cheque_no", width=100),
			col("Maturity", "maturity_date", "Date", 95), col("Age (Days)", "age", "Int", 80), col("Status", "status", width=110),
			money_col("Amount", "base_cheque_amount")]
	columns += [money_col(label, key) for key, label, _lo, _hi in BUCKETS]
	columns += [col("Currency", "currency", "Link", 60, "Currency", hidden=1), col("Party Type", "party_type", hidden=1)]
	totals = {b[0]: sum(flt(r[b[0]]) for r in rows) for b in BUCKETS}
	chart = {"data": {"labels": [b[1] for b in BUCKETS], "datasets": [{"name": _("Amount"), "values": [totals[b[0]] for b in BUCKETS]}]},
		"type": "bar"}
	rs = summary([("Open Cheques", len(rows), "blue", "Int"), ("Not Yet Matured", totals["not_matured"], "green", "Currency", ccy),
		("Matured & Open", sum(v for k, v in totals.items() if k != "not_matured"), "orange", "Currency", ccy),
		("Above 90 Days", totals["b90p"], "red", "Currency", ccy)])
	return columns, data, None, chart, rs
