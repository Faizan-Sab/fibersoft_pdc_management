import frappe
from frappe import _
from frappe.utils import date_diff, flt

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, use_dates=False)
	dates = ""
	if filters.get("from_date"):
		dates += " and cc.clearance_date >= %(from_date)s"
		params["from_date"] = filters.from_date
	if filters.get("to_date"):
		dates += " and cc.clearance_date <= %(to_date)s"
		params["to_date"] = filters.to_date
	rows = frappe.db.sql(f"""select cc.name clearance, cc.clearance_date, cc.bank_account, cc.bank_reference clr_ref, i.bank_reference,
			{T}.name cheque, {T}.transaction_type, {T}.party_type, {T}.party, {T}.party_name, {T}.cheque_no, {T}.bank,
			{T}.maturity_date, {T}.deposit_date, {T}.cheque_deposit, {T}.status, i.currency, i.cheque_amount, i.realized_amount,
			i.bank_charges, i.withholding_tax, i.exchange_rate, i.journal_entry
		from `tabCheque Clearance Item` i join `tabCheque Clearance` cc on cc.name = i.parent
		join {T} on {T}.name = i.cheque
		where cc.docstatus = 1 and {cond} {dates} order by cc.clearance_date, cc.name""", params, as_dict=True)
	ccy = company_currency(filters)
	for r in rows:
		r.bank_reference = r.bank_reference or r.clr_ref
		r.days_to_clear = date_diff(r.clearance_date, r.deposit_date) if r.deposit_date else None
		r.base_realized = flt(r.realized_amount) * flt(r.exchange_rate or 1)
		r.base_currency = ccy
	columns = [col("Clearance", "clearance", "Link", 140, "Cheque Clearance"), col("Clearance Date", "clearance_date", "Date", 100),
		col("Cheque ID", "cheque", "Link", 150, "Post Dated Cheque"), col("Type", "transaction_type", width=80),
		col("Party", "party", "Dynamic Link", 140, "party_type"), col("Party Name", "party_name", width=150),
		col("Cheque No", "cheque_no", width=100), col("Deposit Batch", "cheque_deposit", "Link", 130, "Cheque Deposit"),
		col("Deposit Date", "deposit_date", "Date", 95), col("Days to Clear", "days_to_clear", "Int", 80),
		col("Bank Account", "bank_account", "Link", 150, "Bank Account"), col("Bank Reference", "bank_reference", width=120),
		col("Currency", "currency", "Link", 60, "Currency"), money_col("Cheque Amount", "cheque_amount"),
		money_col("Realized", "realized_amount"), money_col("Bank Charges", "bank_charges"), money_col("Withholding Tax", "withholding_tax"),
		col("Realized (Company Currency)", "base_realized", "Currency", 140, "base_currency"),
		col("Accounting Entry", "journal_entry", "Link", 140, "Journal Entry"), col("Current Status", "status", width=100),
		col("Party Type", "party_type", hidden=1), col("Base Currency", "base_currency", "Link", 60, "Currency", hidden=1)]
	days = [r.days_to_clear for r in rows if r.days_to_clear is not None]
	rs = summary([("Cleared Cheques", len(rows), "green", "Int"), ("Realized", sum(r.base_realized for r in rows), "green", "Currency", ccy),
		("Bank Charges", sum(flt(r.bank_charges) * flt(r.exchange_rate or 1) for r in rows), "red", "Currency", ccy),
		("Avg Days to Clear", flt(sum(days) / len(days), 1) if days else 0, "blue", "Float")])
	return columns, rows, None, None, rs
