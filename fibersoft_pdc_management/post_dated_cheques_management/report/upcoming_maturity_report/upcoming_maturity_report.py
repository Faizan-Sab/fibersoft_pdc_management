import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, nowdate

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency, bucket_of

BUCKETS = [("Overdue", -100000, -1), ("Today", 0, 0), ("Next 7 Days", 1, 7), ("Next 15 Days", 8, 15), ("Next 30 Days", 16, 30),
	("Next 60 Days", 31, 60), ("Next 90 Days", 61, 90), ("Beyond 90 Days", 91, 100000)]
PRE_BANK = ("Received", "In Custody", "Issued", "Delivered", "Expired")


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	days = cint(filters.get("days") or 90)
	today = getdate(nowdate())
	cond, params = conditions(filters, use_dates=False, use_status=False)
	params.update(st=list(PRE_BANK) + ["Deposited", "Submitted for Clearance", "Presented"] if filters.get("include_in_bank") else list(PRE_BANK),
		upto=add_days(today, days), today=today)
	extra = "" if filters.get("include_overdue", 1) else " and maturity_date >= %(today)s"
	rows = frappe.db.sql(f"""select name, transaction_type, party_type, party, party_name, cheque_no, bank, maturity_date,
			currency, cheque_amount, base_cheque_amount, status, responsible_user, current_custodian
		from {T} where {cond} and status in %(st)s and maturity_date <= %(upto)s {extra} order by maturity_date""", params, as_dict=True)
	ccy = company_currency(filters)
	agg = {b[0]: [0, 0.0, 0.0] for b in BUCKETS}
	for r in rows:
		r.days = date_diff(r.maturity_date, today)
		r.bucket = bucket_of(r.days, BUCKETS)
		r.urgency = "Overdue" if r.days < 0 else ("Urgent" if r.days <= 3 else ("Soon" if r.days <= 7 else "Planned"))
		r.base_currency = ccy
		r.receipt = flt(r.base_cheque_amount) if r.transaction_type == "Received" else 0
		r.payment = flt(r.base_cheque_amount) if r.transaction_type == "Issued" else 0
		agg[r.bucket][0] += 1
		agg[r.bucket][1] += r.receipt
		agg[r.bucket][2] += r.payment
	columns = [col("Maturity Date", "maturity_date", "Date", 100), col("Days", "days", "Int", 60), col("Bucket", "bucket", width=110),
		col("Urgency", "urgency", width=85), col("Cheque ID", "name", "Link", 150, "Post Dated Cheque"), col("Type", "transaction_type", width=80),
		col("Party", "party", "Dynamic Link", 140, "party_type"), col("Party Name", "party_name", width=160), col("Cheque No", "cheque_no", width=100),
		col("Bank", "bank", "Link", 110, "Bank"), col("Currency", "currency", "Link", 60, "Currency"), money_col("Amount", "cheque_amount"),
		col("Expected Receipt", "receipt", "Currency", 130, "base_currency"), col("Expected Payment", "payment", "Currency", 130, "base_currency"),
		col("Status", "status", width=110), col("Responsible", "responsible_user", "Link", 130, "User"),
		col("Party Type", "party_type", hidden=1), col("Base Currency", "base_currency", "Link", 60, "Currency", hidden=1)]
	labels = [b[0] for b in BUCKETS if agg[b[0]][0]]
	chart = {"data": {"labels": labels, "datasets": [{"name": _("Receipts"), "values": [agg[l][1] for l in labels]},
		{"name": _("Payments"), "values": [agg[l][2] for l in labels]}]}, "type": "bar"} if labels else None
	rs = summary([("Overdue", agg["Overdue"][1] + agg["Overdue"][2], "red", "Currency", ccy),
		("Maturing Today", agg["Today"][1] + agg["Today"][2], "orange", "Currency", ccy),
		("Next 7 Days", agg["Next 7 Days"][1] + agg["Next 7 Days"][2], "yellow", "Currency", ccy),
		("Expected Receipts", sum(v[1] for v in agg.values()), "green", "Currency", ccy),
		("Expected Payments", sum(v[2] for v in agg.values()), "blue", "Currency", ccy)])
	return columns, rows, None, chart, rs
