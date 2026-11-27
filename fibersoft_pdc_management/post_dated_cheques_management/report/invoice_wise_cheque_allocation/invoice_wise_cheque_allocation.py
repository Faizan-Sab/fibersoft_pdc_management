import frappe
from frappe import _
from frappe.utils import flt

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, use_dates=False)
	extra = ""
	if filters.get("invoice_type"):
		extra += " and a.reference_doctype = %(itype)s"
		params["itype"] = filters.invoice_type
	if filters.get("invoice"):
		extra += " and a.reference_name = %(inv)s"
		params["inv"] = filters.invoice
	if filters.get("from_date"):
		extra += " and a.posting_date >= %(from_date)s"
		params["from_date"] = filters.from_date
	if filters.get("to_date"):
		extra += " and a.posting_date <= %(to_date)s"
		params["to_date"] = filters.to_date
	rows = frappe.db.sql(f"""select a.reference_doctype, a.reference_name, a.posting_date invoice_date, a.due_date, a.invoice_amount,
			a.allocated_amount, {T}.name cheque, {T}.cheque_no, {T}.maturity_date, {T}.status, {T}.party_type, {T}.party,
			{T}.party_name, {T}.currency, {T}.cheque_amount, {T}.transaction_type, {T}.party_settled
		from `tabPDC Invoice Allocation` a join {T} on {T}.name = a.parent
		where a.parenttype = 'Post Dated Cheque' and {cond} {extra}
		order by a.reference_name, {T}.maturity_date""", params, as_dict=True)
	outs = {}
	for r in rows:
		key = (r.reference_doctype, r.reference_name)
		if key not in outs:
			outs[key] = flt(frappe.db.get_value(r.reference_doctype, r.reference_name, "outstanding_amount"))
		r.current_outstanding = outs[key]
		r.settlement = _("Settled in ledger") if r.party_settled else (_("Realized") if r.status in ("Realized", "Cleared") else
			(_("Pending realization") if r.status not in ("Dishonoured", "Returned", "Replaced", "Cancelled") else _("Reversed")))
	columns = [col("Invoice Type", "reference_doctype", "Link", 110, "DocType"), col("Invoice", "reference_name", "Dynamic Link", 150, "reference_doctype"),
		col("Invoice Date", "invoice_date", "Date", 95), col("Due Date", "due_date", "Date", 95),
		col("Party", "party", "Dynamic Link", 140, "party_type"), col("Party Name", "party_name", width=150),
		money_col("Invoice Amount", "invoice_amount"), money_col("Current Outstanding", "current_outstanding"),
		col("Cheque ID", "cheque", "Link", 150, "Post Dated Cheque"), col("Cheque No", "cheque_no", width=100),
		col("Maturity", "maturity_date", "Date", 95), money_col("Allocated", "allocated_amount"), col("Cheque Status", "status", width=110),
		col("Settlement", "settlement", width=140), col("Currency", "currency", "Link", 60, "Currency", hidden=1),
		col("Party Type", "party_type", hidden=1)]
	ccy = company_currency(filters)
	rs = summary([("Invoices", len(outs), "blue", "Int"), ("Allocated", sum(flt(r.allocated_amount) for r in rows), "green", "Currency", ccy),
		("Pending Realization", sum(flt(r.allocated_amount) for r in rows if r.settlement == _("Pending realization")), "orange", "Currency", ccy)])
	return columns, rows, None, None, rs
