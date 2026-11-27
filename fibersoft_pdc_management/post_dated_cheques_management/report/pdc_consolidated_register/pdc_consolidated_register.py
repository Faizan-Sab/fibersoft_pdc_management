import frappe
from frappe import _
from frappe.utils import flt, date_diff, nowdate

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, docstatus="in (1, 2)" if filters.get("include_cancelled") else "= 1")
	rows = frappe.db.sql(f"""
		select name, transaction_type, party_type, party, party_name, cheque_no, bank, posting_date, cheque_date,
			maturity_date, currency, cheque_amount, base_cheque_amount, allocated_amount, unallocated_amount,
			current_custodian, current_location, status, company_bank_account, purpose,
			(select group_concat(distinct a.reference_name separator ', ') from `tabPDC Invoice Allocation` a
				where a.parent = {T}.name and a.parenttype = 'Post Dated Cheque') as related_invoice
		from {T} where {cond} order by maturity_date asc, name asc""", params, as_dict=True)
	ccy = company_currency(filters)
	open_st = ("Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired")
	for r in rows:
		r.days_to_maturity = date_diff(r.maturity_date, nowdate()) if r.status in open_st else None
		r.base_currency = ccy
	columns = [
		col("Cheque ID", "name", "Link", 150, "Post Dated Cheque"),
		col("Type", "transaction_type", width=80),
		col("Party Type", "party_type", width=90),
		col("Party", "party", "Dynamic Link", 150, "party_type"),
		col("Party Name", "party_name", width=160),
		col("Cheque No", "cheque_no", width=100),
		col("Bank", "bank", "Link", 120, "Bank"),
		col("Posting Date", "posting_date", "Date", 95),
		col("Cheque Date", "cheque_date", "Date", 95),
		col("Maturity Date", "maturity_date", "Date", 95),
		col("Currency", "currency", "Link", 70, "Currency"),
		money_col("Amount", "cheque_amount"),
		col("Amount (Company Currency)", "base_cheque_amount", "Currency", 140, "base_currency"),
		money_col("Allocated Amount", "allocated_amount"),
		money_col("Unallocated Amount", "unallocated_amount"),
		col("Current Custodian", "current_custodian", "Link", 140, "User"),
		col("Current Location", "current_location", width=110),
		col("Status", "status", width=130),
		col("Related Invoice", "related_invoice", width=180),
		col("Days to Maturity", "days_to_maturity", "Int", 90),
		col("Base Currency", "base_currency", "Link", 60, "Currency", hidden=1),
	]
	recv = sum(flt(r.base_cheque_amount) for r in rows if r.transaction_type == "Received" and r.status != "Cancelled")
	iss = sum(flt(r.base_cheque_amount) for r in rows if r.transaction_type == "Issued" and r.status != "Cancelled")
	by_status = {}
	for r in rows:
		by_status[r.status] = by_status.get(r.status, 0) + flt(r.base_cheque_amount)
	chart = {"data": {"labels": list(by_status.keys()), "datasets": [{"name": _("Amount"), "values": list(by_status.values())}]},
		"type": "donut", "height": 260} if by_status else None
	report_summary = summary([
		("Cheques", len(rows), "blue", "Int"),
		("Received", recv, "green", "Currency", ccy),
		("Issued", iss, "orange", "Currency", ccy),
		("Net", recv - iss, "blue" if recv >= iss else "red", "Currency", ccy),
	])
	return columns, rows, None, chart, report_summary
