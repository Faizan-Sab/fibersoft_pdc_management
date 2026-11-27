import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency

OVERDUE = ("Received", "In Custody", "Expired", "Issued", "Delivered")


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	as_on = getdate(filters.get("as_on_date") or nowdate())
	cond, params = conditions(filters, use_dates=False, use_status=False)
	params.update(st=list(OVERDUE), as_on=as_on)
	rows = frappe.db.sql(f"""select name, transaction_type, party_type, party, party_name, cheque_no, bank, cheque_date, maturity_date,
			currency, cheque_amount, base_cheque_amount, status, current_custodian, current_location, responsible_user, dishonour_count
		from {T} where {cond} and status in %(st)s and maturity_date < %(as_on)s order by maturity_date""", params, as_dict=True)
	ccy = company_currency(filters)
	for r in rows:
		r.days_overdue = date_diff(as_on, r.maturity_date)
		r.base_currency = ccy
		r.action = _("Deposit immediately") if r.transaction_type == "Received" and r.status != "Expired" else (
			_("Return / replace (stale)") if r.status == "Expired" else _("Confirm presentation / funds"))
	columns = [col("Cheque ID", "name", "Link", 150, "Post Dated Cheque"), col("Type", "transaction_type", width=80),
		col("Party", "party", "Dynamic Link", 140, "party_type"), col("Party Name", "party_name", width=160),
		col("Cheque No", "cheque_no", width=100), col("Bank", "bank", "Link", 110, "Bank"), col("Maturity Date", "maturity_date", "Date", 100),
		col("Days Overdue", "days_overdue", "Int", 90), col("Currency", "currency", "Link", 60, "Currency"), money_col("Amount", "cheque_amount"),
		col("Amount (Company Currency)", "base_cheque_amount", "Currency", 140, "base_currency"), col("Status", "status", width=100),
		col("Custodian", "current_custodian", "Link", 130, "User"), col("Location", "current_location", width=100),
		col("Responsible", "responsible_user", "Link", 130, "User"), col("Suggested Action", "action", width=170),
		col("Party Type", "party_type", hidden=1), col("Base Currency", "base_currency", "Link", 60, "Currency", hidden=1)]
	recv = sum(flt(r.base_cheque_amount) for r in rows if r.transaction_type == "Received")
	iss = sum(flt(r.base_cheque_amount) for r in rows if r.transaction_type == "Issued")
	rs = summary([("Overdue Cheques", len(rows), "red", "Int"), ("Overdue Receivable", recv, "red", "Currency", ccy),
		("Overdue Payable", iss, "orange", "Currency", ccy),
		("Oldest (days)", max([r.days_overdue for r in rows] or [0]), "grey", "Int")])
	return columns, rows, None, None, rs
