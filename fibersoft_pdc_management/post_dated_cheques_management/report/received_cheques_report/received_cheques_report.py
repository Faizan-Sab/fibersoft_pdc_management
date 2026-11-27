import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate, date_diff

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency

TT = "Received"
PARTY = "Customer" if TT == "Received" else "Supplier"
FINAL = "Realized" if TT == "Received" else "Cleared"
OPEN = ("Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired")
GROUP_FIELDS = {
	PARTY + "-wise": ("party", "party_name"),
	"Bank-wise": ("bank", None),
	"Date-wise": ("posting_date", None),
	"Status-wise": ("status", None),
	"Maturity-wise": ("maturity_month", None),
}


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	cond, params = conditions(filters, tt=TT)
	rows = frappe.db.sql(f"""select name, party, party_name, cheque_no, bank, company_bank_account, posting_date, cheque_date,
			maturity_date, date_format(maturity_date, '%%Y-%%m') maturity_month, currency, cheque_amount, base_cheque_amount,
			status, dishonour_count, clearance_date, purpose
		from {T} where {cond} order by maturity_date""", params, as_dict=True)
	ccy = company_currency(filters)
	group_by = filters.get("group_by") or "Detail"
	if TT == "Issued" and filters.get("upcoming_only"):
		rows = [r for r in rows if r.status in ("Issued", "Delivered", "Presented") and getdate(r.maturity_date) >= getdate(nowdate())]
	total = sum(flt(r.base_cheque_amount) for r in rows)
	done = sum(flt(r.base_cheque_amount) for r in rows if r.status == FINAL)
	outstanding = sum(flt(r.base_cheque_amount) for r in rows if r.status in OPEN)
	dsh = sum(flt(r.base_cheque_amount) for r in rows if r.dishonour_count)
	rs = summary([("Cheques", len(rows), "blue", "Int"), ("Total", total, "blue", "Currency", ccy),
		(FINAL, done, "green", "Currency", ccy), ("Outstanding", outstanding, "orange", "Currency", ccy),
		("Dishonoured", dsh, "red", "Currency", ccy)])
	if group_by == "Detail":
		for r in rows:
			r.days_to_maturity = date_diff(r.maturity_date, nowdate()) if r.status in OPEN else None
			r.base_currency = ccy
		columns = [col("Cheque ID", "name", "Link", 150, "Post Dated Cheque"), col(PARTY, "party", "Link", 140, PARTY),
			col("Party Name", "party_name", width=160), col("Cheque No", "cheque_no", width=100), col("Bank", "bank", "Link", 120, "Bank"),
			col("Posting Date", "posting_date", "Date", 95), col("Maturity Date", "maturity_date", "Date", 95),
			col("Currency", "currency", "Link", 70, "Currency"), money_col("Amount", "cheque_amount"),
			col("Amount (Company Currency)", "base_cheque_amount", "Currency", 140, "base_currency"),
			col("Status", "status", width=130), col("Days to Maturity", "days_to_maturity", "Int", 90),
			col("Purpose", "purpose", width=110), col("Base Currency", "base_currency", "Link", 60, "Currency", hidden=1)]
		if TT == "Issued":
			columns.insert(5, col("Issuing Account", "company_bank_account", "Link", 150, "Bank Account"))
		return columns, rows, None, None, rs
	field, name_field = GROUP_FIELDS.get(group_by, ("party", "party_name"))
	groups = {}
	for r in rows:
		key = r.get(field) or _("Not set")
		g = groups.setdefault(key, frappe._dict(group=key, label=r.get(name_field) if name_field else key, count=0, total=0,
			done=0, outstanding=0, dishonoured=0, overdue=0, next_maturity=None, currency=ccy))
		amt = flt(r.base_cheque_amount)
		g.count += 1
		g.total += amt
		if r.status == FINAL:
			g.done += amt
		if r.status in OPEN:
			g.outstanding += amt
			if not g.next_maturity or r.maturity_date < g.next_maturity:
				g.next_maturity = r.maturity_date
			if getdate(r.maturity_date) < getdate(nowdate()) and r.status in ("Received", "In Custody", "Expired", "Issued", "Delivered"):
				g.overdue += amt
		if r.dishonour_count:
			g.dishonoured += amt
	data = sorted(groups.values(), key=lambda g: -g.total if field not in ("posting_date", "maturity_month") else 0)
	if field in ("posting_date", "maturity_month"):
		data = sorted(groups.values(), key=lambda g: str(g.group))
	gtype = {"party": ("Link", PARTY), "bank": ("Link", "Bank"), "posting_date": ("Date", None)}.get(field, ("Data", None))
	columns = [col(group_by.replace("-wise", ""), "group", gtype[0], 160, gtype[1])]
	if name_field:
		columns.append(col("Name", "label", width=180))
	columns += [col("Cheques", "count", "Int", 80), money_col("Total Amount", "total"), money_col(FINAL, "done"),
		money_col("Outstanding", "outstanding"), money_col("Overdue", "overdue"), money_col("Dishonoured", "dishonoured"),
		col("Next Maturity", "next_maturity", "Date", 100), col("Currency", "currency", "Link", 60, "Currency", hidden=1)]
	chart = {"data": {"labels": [str(g.label or g.group)[:20] for g in data[:12]],
		"datasets": [{"name": _("Outstanding"), "values": [g.outstanding for g in data[:12]]},
			{"name": _(FINAL), "values": [g.done for g in data[:12]]}]}, "type": "bar", "barOptions": {"stacked": 1}} if data else None
	return columns, data, None, chart, rs
