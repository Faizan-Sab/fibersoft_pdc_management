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
		extra += " and d.dishonour_date >= %(from_date)s"
		params["from_date"] = filters.from_date
	if filters.get("to_date"):
		extra += " and d.dishonour_date <= %(to_date)s"
		params["to_date"] = filters.to_date
	if filters.get("dishonour_reason"):
		extra += " and d.dishonour_reason = %(reason)s"
		params["reason"] = filters.dishonour_reason
	if filters.get("recovery_status"):
		extra += " and d.recovery_status = %(rstatus)s"
		params["rstatus"] = filters.recovery_status
	rows = frappe.db.sql(f"""select d.name, d.dishonour_date, d.dishonour_reason, d.reason_details, d.bank_memo_no, d.bank_charges,
			d.charges_recoverable_from_party, d.recovery_status, d.follow_up_date, d.recovered_amount, d.replacement_cheque,
			d.reversal_journal_entry, d.responsible_user, {T}.name cheque, {T}.transaction_type, {T}.party_type, {T}.party,
			{T}.party_name, {T}.cheque_no, {T}.bank, {T}.currency, {T}.cheque_amount, {T}.base_cheque_amount, {T}.dishonour_count,
			{T}.status cheque_status
		from `tabDishonoured Cheque` d join {T} on {T}.name = d.cheque
		where d.docstatus = 1 and {cond} {extra} order by d.dishonour_date desc""", params, as_dict=True)
	ccy = company_currency(filters)
	for r in rows:
		r.outstanding = 0 if r.recovery_status in ("Recovered", "Replaced", "Returned", "Written Off") else flt(r.cheque_amount) - flt(r.recovered_amount)
		r.base_currency = ccy
	columns = [col("Dishonour", "name", "Link", 140, "Dishonoured Cheque"), col("Date", "dishonour_date", "Date", 95),
		col("Cheque ID", "cheque", "Link", 150, "Post Dated Cheque"), col("Type", "transaction_type", width=80),
		col("Party", "party", "Dynamic Link", 140, "party_type"), col("Party Name", "party_name", width=150), col("Cheque No", "cheque_no", width=100),
		col("Bank", "bank", "Link", 110, "Bank"), col("Reason", "dishonour_reason", width=130), col("Bank Memo", "bank_memo_no", width=100),
		col("Currency", "currency", "Link", 60, "Currency"), money_col("Amount", "cheque_amount"), money_col("Bank Charges", "bank_charges"),
		col("Recovery Status", "recovery_status", width=120), col("Follow-up Date", "follow_up_date", "Date", 100),
		money_col("Recovered", "recovered_amount"), money_col("Outstanding", "outstanding"),
		col("Times Dishonoured", "dishonour_count", "Int", 80), col("Replacement Cheque", "replacement_cheque", "Link", 150, "Post Dated Cheque"),
		col("Reversal Entry", "reversal_journal_entry", "Link", 140, "Journal Entry"), col("Responsible", "responsible_user", "Link", 130, "User"),
		col("Party Type", "party_type", hidden=1)]
	reasons = {}
	for r in rows:
		reasons[r.dishonour_reason or _("Not specified")] = reasons.get(r.dishonour_reason or _("Not specified"), 0) + flt(r.base_cheque_amount)
	chart = {"data": {"labels": list(reasons), "datasets": [{"name": _("Amount"), "values": list(reasons.values())}]}, "type": "pie"} if reasons else None
	rs = summary([("Dishonoured", len(rows), "red", "Int"), ("Amount", sum(flt(r.base_cheque_amount) for r in rows), "red", "Currency", ccy),
		("Bank Charges", sum(flt(r.bank_charges) for r in rows), "orange", "Currency", ccy),
		("Still Outstanding", sum(flt(r.outstanding) for r in rows), "red", "Currency", ccy)])
	return columns, rows, None, chart, rs
