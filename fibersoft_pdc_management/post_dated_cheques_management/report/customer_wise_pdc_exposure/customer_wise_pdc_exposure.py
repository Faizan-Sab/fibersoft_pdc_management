import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency

TT = "Received"
PARTY = "Customer" if TT == "Received" else "Supplier"
INV = "Sales Invoice" if TT == "Received" else "Purchase Invoice"
FINAL = "Realized" if TT == "Received" else "Cleared"
OPEN = ("Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired")
OVERDUE = ("Received", "In Custody", "Expired", "Issued", "Delivered")


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	if filters.get("party"):
		filters.party_type = PARTY
	cond, params = conditions(filters, tt=TT, use_status=False)
	params["pt"] = PARTY
	params["today"] = getdate(nowdate())
	params["upto"] = add_days(params["today"], int(filters.get("upcoming_days") or 30))
	rows = frappe.db.sql(f"""select party, max(party_name) party_name, count(*) cheques,
			sum(base_cheque_amount) total,
			sum(base_cheque_amount * allocated_amount / cheque_amount) allocated,
			sum(case when status in %(open)s then base_cheque_amount else 0 end) outstanding,
			sum(case when status = %(final)s then base_cheque_amount else 0 end) done,
			sum(case when dishonour_count > 0 then base_cheque_amount else 0 end) dishonoured,
			sum(dishonour_count) dishonour_count,
			sum(case when status in %(open)s and maturity_date between %(today)s and %(upto)s then base_cheque_amount else 0 end) upcoming,
			sum(case when status in %(od)s and maturity_date < %(today)s then base_cheque_amount else 0 end) overdue,
			min(case when status in %(open)s then maturity_date end) next_maturity
		from {T} where {cond} and party_type = %(pt)s group by party order by outstanding desc""",
		dict(params, open=list(OPEN), final=FINAL, od=list(OVERDUE)), as_dict=True)
	ccy = company_currency(filters)
	inv_out = {}
	if rows and frappe.has_permission(INV, "read"):
		f = "customer" if PARTY == "Customer" else "supplier"
		comp = "and company = %(company)s" if filters.get("company") else ""
		for r in frappe.db.sql(f"""select {f} party, sum(outstanding_amount * conversion_rate) amt from `tab{INV}`
				where docstatus = 1 and {f} in %(parties)s {comp} group by {f}""",
				{"parties": [r.party for r in rows], "company": filters.get("company")}, as_dict=True):
			inv_out[r.party] = flt(r.amt)
	for r in rows:
		r.currency = ccy
		r.invoice_outstanding = inv_out.get(r.party, 0)
		r.coverage = flt(flt(r.outstanding) / r.invoice_outstanding * 100, 1) if r.invoice_outstanding else None
	columns = [col(PARTY, "party", "Link", 150, PARTY), col("Name", "party_name", width=180), col("Cheques", "cheques", "Int", 70),
		money_col("Total " + ("Received" if TT == "Received" else "Issued"), "total"), money_col("Total Allocated", "allocated"),
		money_col("Total Outstanding", "outstanding"), money_col("Total " + FINAL, "done"), money_col("Total Dishonoured", "dishonoured"),
		col("Dishonours", "dishonour_count", "Int", 80), money_col("Upcoming Maturity", "upcoming"), money_col("Overdue Amount", "overdue"),
		col("Next Maturity", "next_maturity", "Date", 100), money_col("Invoice Outstanding", "invoice_outstanding"),
		col("PDC Coverage %", "coverage", "Percent", 100), col("Currency", "currency", "Link", 60, "Currency", hidden=1)]
	if TT == "Issued":
		columns = [c for c in columns if c["fieldname"] != "allocated"]
	top = rows[:10]
	chart = {"data": {"labels": [(r.party_name or r.party)[:22] for r in top], "datasets": [
		{"name": _("Outstanding"), "values": [flt(r.outstanding) for r in top]},
		{"name": _("Overdue"), "values": [flt(r.overdue) for r in top]}]}, "type": "bar"} if top else None
	rs = summary([(PARTY + "s", len(rows), "blue", "Int"), ("Outstanding PDCs", sum(flt(r.outstanding) for r in rows), "orange", "Currency", ccy),
		("Overdue", sum(flt(r.overdue) for r in rows), "red", "Currency", ccy),
		("Upcoming", sum(flt(r.upcoming) for r in rows), "blue", "Currency", ccy),
		("Invoice Outstanding", sum(flt(r.invoice_outstanding) for r in rows), "grey", "Currency", ccy)])
	return columns, rows, None, chart, rs
