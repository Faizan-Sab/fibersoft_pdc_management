import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate, get_first_day, get_last_day, add_months

from fibersoft_pdc_management.pdc.report_utils import T, check_access, conditions, col, money_col, summary, company_currency

OPEN_RECV = ("Received", "In Custody", "Deposited", "Submitted for Clearance")
OPEN_ISS = ("Issued", "Delivered", "Presented")


def period_key(d, periodicity):
	d = getdate(d)
	if periodicity == "Daily":
		return d, d
	if periodicity == "Weekly":
		start = add_days(d, -d.weekday())
		return start, add_days(start, 6)
	return get_first_day(d), get_last_day(d)


def execute(filters=None):
	check_access()
	filters = frappe._dict(filters or {})
	today = getdate(nowdate())
	start = getdate(filters.get("from_date") or today)
	end = getdate(filters.get("to_date") or add_months(today, 3))
	periodicity = filters.get("periodicity") or "Weekly"
	cond, params = conditions(filters, use_dates=False, use_status=False)
	params.update(st=list(OPEN_RECV + OPEN_ISS), end=end)
	rows = frappe.db.sql(f"""select transaction_type tt, maturity_date, base_cheque_amount amt from {T}
		where {cond} and status in %(st)s and maturity_date <= %(end)s""", params, as_dict=True)
	ccy = company_currency(filters)
	periods = {}
	d = start
	while d <= end and len(periods) < 400:
		s, e = period_key(d, periodicity)
		periods.setdefault(s, frappe._dict(period_start=s, period_end=e, receipts=0, payments=0, receipt_count=0, payment_count=0, currency=ccy))
		d = add_days(e, 1)
	first = min(periods) if periods else start
	overdue_r = overdue_p = 0
	for r in rows:
		md = getdate(r.maturity_date)
		if md < start:
			if not filters.get("include_overdue"):
				if r.tt == "Received":
					overdue_r += flt(r.amt)
				else:
					overdue_p += flt(r.amt)
				continue
			md = start
		s, _e = period_key(md, periodicity)
		p = periods.get(s) or periods.get(first)
		if r.tt == "Received":
			p.receipts += flt(r.amt)
			p.receipt_count += 1
		else:
			p.payments += flt(r.amt)
			p.payment_count += 1
	data, cum = [], flt(filters.get("opening_balance"))
	for s in sorted(periods):
		p = periods[s]
		p.net = flt(p.receipts - p.payments, 2)
		cum += p.net
		p.cumulative = flt(cum, 2)
		p.period = s.strftime("%d %b %Y") if periodicity == "Daily" else (
			f"{s.strftime('%d %b')} – {p.period_end.strftime('%d %b %Y')}" if periodicity == "Weekly" else s.strftime("%b %Y"))
		data.append(p)
	columns = [col("Period", "period", width=170), col("From", "period_start", "Date", 95), col("To", "period_end", "Date", 95),
		col("Receipt Cheques", "receipt_count", "Int", 80), money_col("Expected Receipts", "receipts", 140),
		col("Payment Cheques", "payment_count", "Int", 80), money_col("Expected Payments", "payments", 140),
		money_col("Net Expected Cash Flow", "net", 150), money_col("Cumulative Net", "cumulative", 140),
		col("Currency", "currency", "Link", 60, "Currency", hidden=1)]
	chart = {"data": {"labels": [p.period for p in data], "datasets": [
		{"name": _("Expected Receipts"), "values": [p.receipts for p in data], "chartType": "bar"},
		{"name": _("Expected Payments"), "values": [p.payments for p in data], "chartType": "bar"},
		{"name": _("Cumulative Net"), "values": [p.cumulative for p in data], "chartType": "line"}]},
		"type": "axis-mixed"} if data else None
	tr, tp = sum(p.receipts for p in data), sum(p.payments for p in data)
	rs = summary([("Expected Receipts", tr, "green", "Currency", ccy), ("Expected Payments", tp, "red", "Currency", ccy),
		("Net Expected", tr - tp, "green" if tr >= tp else "red", "Currency", ccy),
		("Overdue (excluded)", overdue_r - overdue_p, "orange", "Currency", ccy)])
	return columns, data, None, chart, rs
