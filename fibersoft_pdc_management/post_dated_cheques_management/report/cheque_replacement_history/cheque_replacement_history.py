import frappe
from frappe import _
from frappe.utils import flt

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, use_dates=False, use_status=False)
	extra = ""
	if filters.get("from_date"):
		extra += " and r.replacement_date >= %(from_date)s"
		params["from_date"] = filters.from_date
	if filters.get("to_date"):
		extra += " and r.replacement_date <= %(to_date)s"
		params["to_date"] = filters.to_date
	rows = frappe.db.sql(f"""select r.name, r.replacement_date, r.replacement_reason, r.reason_details, r.original_status,
			{T}.name original_cheque, {T}.cheque_no original_no, {T}.cheque_amount original_amount, {T}.maturity_date original_maturity,
			{T}.transaction_type, {T}.party_type, {T}.party, {T}.party_name, {T}.currency,
			n.name new_cheque, n.cheque_no new_no, n.cheque_amount new_amount, n.maturity_date new_maturity, n.status new_status,
			r.reversal_journal_entry
		from `tabCheque Replacement` r join {T} on {T}.name = r.original_cheque
		left join `tabPost Dated Cheque` n on n.name = r.new_cheque
		where r.docstatus = 1 and {cond} {extra} order by r.replacement_date desc""", params, as_dict=True)
	from fibersoft_pdc_management.pdc.api import get_replacement_chain
	for r in rows:
		chain = get_replacement_chain(r.new_cheque or r.original_cheque)
		r.chain = " → ".join(f"{c.cheque_no}" for c in chain)
		r.chain_length = len(chain)
		r.days_extended = (r.new_maturity - r.original_maturity).days if r.new_maturity and r.original_maturity else None
		r.amount_change = flt(r.new_amount) - flt(r.original_amount)
	columns = [col("Replacement", "name", "Link", 140, "Cheque Replacement"), col("Date", "replacement_date", "Date", 95),
		col("Reason", "replacement_reason", width=150), col("Type", "transaction_type", width=80),
		col("Party", "party", "Dynamic Link", 140, "party_type"), col("Party Name", "party_name", width=150),
		col("Original Cheque", "original_cheque", "Link", 150, "Post Dated Cheque"), col("Original No", "original_no", width=100),
		col("Original Status", "original_status", width=100), money_col("Original Amount", "original_amount"),
		col("Original Maturity", "original_maturity", "Date", 100), col("New Cheque", "new_cheque", "Link", 150, "Post Dated Cheque"),
		col("New No", "new_no", width=100), money_col("New Amount", "new_amount"), col("New Maturity", "new_maturity", "Date", 100),
		col("Days Extended", "days_extended", "Int", 80), money_col("Amount Change", "amount_change"), col("New Status", "new_status", width=100),
		col("Replacement Chain", "chain", width=220), col("Chain Length", "chain_length", "Int", 70),
		col("Currency", "currency", "Link", 60, "Currency", hidden=1), col("Party Type", "party_type", hidden=1)]
	rs = summary([("Replacements", len(rows), "purple", "Int"),
		("Avg Days Extended", flt(sum(r.days_extended or 0 for r in rows) / len(rows), 1) if rows else 0, "blue", "Float"),
		("Multi-step Chains", len([r for r in rows if r.chain_length > 2]), "orange", "Int")])
	return columns, rows, None, None, rs
