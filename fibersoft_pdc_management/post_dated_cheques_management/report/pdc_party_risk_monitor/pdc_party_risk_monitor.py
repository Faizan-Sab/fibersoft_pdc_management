import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency
from fibersoft_pdc_management.pdc.risk import party_risk_flags

OPEN = ("Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired")
OVERDUE = ("Received", "In Custody", "Expired", "Issued", "Delivered")


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, use_status=False)
	params.update(open=list(OPEN), od=list(OVERDUE), today=getdate(nowdate()))
	rows = frappe.db.sql(f"""select party_type, party, max(party_name) party_name, transaction_type, count(*) cheques,
			sum(case when status in %(open)s then base_cheque_amount else 0 end) open_amount,
			sum(case when status in %(open)s then 1 else 0 end) open_count,
			sum(dishonour_count) dishonoured_count,
			sum(case when dishonour_count > 0 then base_cheque_amount else 0 end) dishonoured_amount,
			sum(case when status in %(od)s and maturity_date < %(today)s then 1 else 0 end) overdue_count,
			sum(case when status in %(od)s and maturity_date < %(today)s then base_cheque_amount else 0 end) overdue_amount
		from {T} where {cond} and party_type in ('Customer', 'Supplier') group by party_type, party, transaction_type""", params, as_dict=True)
	ccy = company_currency(filters)
	totals = {"Received": sum(flt(r.open_amount) for r in rows if r.transaction_type == "Received"),
		"Issued": sum(flt(r.open_amount) for r in rows if r.transaction_type == "Issued")}
	out = []
	for r in rows:
		inv = "Sales Invoice" if r.party_type == "Customer" else "Purchase Invoice"
		fld = "customer" if r.party_type == "Customer" else "supplier"
		comp = " and company = %(c)s" if filters.get("company") else ""
		r.invoice_outstanding = flt(frappe.db.sql(f"select sum(outstanding_amount * conversion_rate) from `tab{inv}` where docstatus=1 and {fld}=%(p)s{comp}",
			{"p": r.party, "c": filters.get("company")})[0][0])
		r.coverage = flt(flt(r.open_amount) / r.invoice_outstanding * 100, 1) if r.invoice_outstanding else None
		r.concentration = flt(flt(r.open_amount) / totals[r.transaction_type] * 100, 1) if totals.get(r.transaction_type) else 0
		flags = party_risk_flags(r, totals.get(r.transaction_type))
		r.risk_flags = "; ".join(f["label"] for f in flags)
		r.risk_level = "High" if any(f["level"] == "high" for f in flags) else ("Medium" if flags else "Low")
		r.risk_score = min(100, cint(r.dishonoured_count) * 25 + cint(r.overdue_count) * 10 + cint(r.concentration // 5))
		r.currency = ccy
		if filters.get("only_flagged") and not flags:
			continue
		out.append(r)
	out.sort(key=lambda r: (-r.risk_score, -flt(r.open_amount)))
	columns = [col("Risk Level", "risk_level", width=85), col("Risk Score", "risk_score", "Int", 80), col("Party Type", "party_type", width=90),
		col("Party", "party", "Dynamic Link", 150, "party_type"), col("Party Name", "party_name", width=170), col("Type", "transaction_type", width=80),
		col("Cheques", "cheques", "Int", 70), money_col("Open PDC Exposure", "open_amount"), money_col("Invoice Outstanding", "invoice_outstanding"),
		col("PDC Coverage %", "coverage", "Percent", 100), col("Concentration %", "concentration", "Percent", 100),
		col("Dishonours", "dishonoured_count", "Int", 80), money_col("Dishonoured Amount", "dishonoured_amount"),
		col("Overdue Cheques", "overdue_count", "Int", 80), money_col("Overdue Amount", "overdue_amount"),
		col("Risk Flags", "risk_flags", width=300), col("Currency", "currency", "Link", 60, "Currency", hidden=1)]
	rs = summary([("High Risk", len([r for r in out if r.risk_level == "High"]), "red", "Int"),
		("Medium Risk", len([r for r in out if r.risk_level == "Medium"]), "orange", "Int"),
		("Exposure at Risk", sum(flt(r.open_amount) for r in out if r.risk_level != "Low"), "red", "Currency", ccy)])
	return columns, out, None, None, rs
