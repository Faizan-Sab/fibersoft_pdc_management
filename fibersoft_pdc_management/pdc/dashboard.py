"""Data API of the PDC Dashboard.  Every figure is computed live from submitted cheques and
honours the user's permissions (user permissions on Company etc. via match conditions)."""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, date_diff, flt, get_first_day, get_last_day, getdate, nowdate

from fibersoft_pdc_management.pdc.constants import OPEN_STATUSES, OVERDUE_STATUSES, PRE_BANK_RECEIVED, PRE_BANK_ISSUED

T = "`tabPost Dated Cheque`"
LIFECYCLE = ["Received", "In Custody", "Issued", "Delivered", "Deposited", "Submitted for Clearance", "Presented",
	"Cleared", "Realized", "Dishonoured", "Returned", "Replaced", "Expired", "Cancelled"]
MATURITY_BUCKETS = [("Today", 0, 0), ("1–7 Days", 1, 7), ("8–15 Days", 8, 15), ("16–30 Days", 16, 30),
	("31–60 Days", 31, 60), ("61–90 Days", 61, 90)]


def _filters(filters):
	f = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else (filters or {}))
	today = getdate(nowdate())
	f.to_date = getdate(f.to_date) if f.get("to_date") else get_last_day(today)
	f.from_date = getdate(f.from_date) if f.get("from_date") else get_first_day(add_months(today, -5))
	if f.from_date > f.to_date:
		frappe.throw(_("From Date cannot be after To Date"))
	return f


def _base_conditions(f, params, include_status=True):
	conds = ["1=1"]
	if f.get("company"):
		conds.append(f"{T}.company = %(company)s")
		params["company"] = f.company
	if f.get("transaction_type"):
		conds.append(f"{T}.transaction_type = %(tt)s")
		params["tt"] = f.transaction_type
	if f.get("customer") and f.get("supplier"):
		conds.append(f"(({T}.party_type='Customer' and {T}.party=%(customer)s) or ({T}.party_type='Supplier' and {T}.party=%(supplier)s))")
		params.update(customer=f.customer, supplier=f.supplier)
	elif f.get("customer"):
		conds.append(f"{T}.party_type='Customer' and {T}.party=%(customer)s")
		params["customer"] = f.customer
	elif f.get("supplier"):
		conds.append(f"{T}.party_type='Supplier' and {T}.party=%(supplier)s")
		params["supplier"] = f.supplier
	if f.get("bank"):
		conds.append(f"{T}.bank = %(bank)s")
		params["bank"] = f.bank
	if f.get("currency"):
		conds.append(f"{T}.currency = %(currency)s")
		params["currency"] = f.currency
	if include_status and f.get("status"):
		conds.append(f"{T}.status = %(status)s")
		params["status"] = f.status
	match = frappe.build_match_conditions("Post Dated Cheque")
	if match:
		conds.append(f"({match})")
	return " and ".join(conds)


def _q(sql, params):
	return frappe.db.sql(sql, params, as_dict=True)


def _flow_rows(f, start, end):
	params = {"from": start, "to": end}
	cond = _base_conditions(f, params)
	return _q(f"""select transaction_type tt, status, docstatus, (cheque_deposit is not null and cheque_deposit != '') dep,
			(dishonour_count > 0) dsh, count(*) cnt, sum(base_cheque_amount) amt
		from {T} where {cond} and posting_date between %(from)s and %(to)s and docstatus in (1, 2)
		group by tt, status, docstatus, dep, dsh""", params)


def _agg(rows, pred):
	cnt = amt = 0
	for r in rows:
		if pred(r):
			cnt += cint(r.cnt)
			amt += flt(r.amt)
	return cnt, flt(amt, 2)


FLOW_KPIS = [
	("received", _("Total PDCs Received"), lambda r: r.docstatus == 1 and r.tt == "Received", {"transaction_type": "Received"}),
	("issued", _("Total PDCs Issued"), lambda r: r.docstatus == 1 and r.tt == "Issued", {"transaction_type": "Issued"}),
	("custody", _("PDC Amount in Custody"), lambda r: r.docstatus == 1 and r.tt == "Received" and r.status in PRE_BANK_RECEIVED,
		{"transaction_type": "Received", "status": ["in", list(PRE_BANK_RECEIVED)]}),
	("deposited", _("Received Cheques Deposited"), lambda r: r.docstatus == 1 and r.tt == "Received" and cint(r.dep),
		{"transaction_type": "Received", "cheque_deposit": ["is", "set"]}),
	("realized", _("Cheques Realized / Cleared"), lambda r: r.docstatus == 1 and r.status in ("Realized", "Cleared"),
		{"status": ["in", ["Realized", "Cleared"]]}),
	("outstanding", _("Outstanding PDCs"), lambda r: r.docstatus == 1 and r.status in OPEN_STATUSES,
		{"status": ["in", list(OPEN_STATUSES)]}),
	("dishonoured", _("Dishonoured Cheques"), lambda r: r.docstatus == 1 and cint(r.dsh), {"dishonour_count": [">", 0]}),
	("cancelled", _("Cancelled Cheques"), lambda r: r.docstatus == 2, {"docstatus": 2}),
]


def _window_kpi(f, start, end, statuses):
	params = {"from": start, "to": end, "st": list(statuses)}
	cond = _base_conditions(f, params, include_status=False)
	r = _q(f"""select count(*) cnt, coalesce(sum(base_cheque_amount), 0) amt from {T}
		where {cond} and docstatus = 1 and status in %(st)s and maturity_date between %(from)s and %(to)s""", params)[0]
	return cint(r.cnt), flt(r.amt, 2)


def _change(cur, prev):
	if not prev:
		return None
	return flt((cur - prev) / prev * 100, 1)


@frappe.whitelist()
def get_dashboard_data(filters=None):
	if not frappe.has_permission("Post Dated Cheque", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	f = _filters(filters)
	today = getdate(nowdate())
	days = date_diff(f.to_date, f.from_date) + 1
	prev_to = add_days(f.from_date, -1)
	prev_from = add_days(prev_to, -(days - 1))

	cur_rows = _flow_rows(f, f.from_date, f.to_date)
	prev_rows = _flow_rows(f, prev_from, prev_to)
	total_cnt, total_amt = _agg(cur_rows, lambda r: r.docstatus == 1)
	kpis = {}
	base_route = {"posting_date": ["between", [str(f.from_date), str(f.to_date)]]}
	for key, label, pred, route in FLOW_KPIS:
		cnt, amt = _agg(cur_rows, pred)
		pcnt, pamt = _agg(prev_rows, pred)
		r = dict(base_route)
		r.update(route)
		kpis[key] = {"label": label, "count": cnt, "amount": amt, "prev_count": pcnt, "prev_amount": pamt,
			"change": _change(amt, pamt), "percent": flt(amt / total_amt * 100, 1) if total_amt and key not in ("received", "issued") else None,
			"route": r, "basis": _("Posted in period")}
	if total_amt:
		recv, iss = kpis["received"]["amount"], kpis["issued"]["amount"]
		kpis["received"]["percent"] = flt(recv / total_amt * 100, 1)
		kpis["issued"]["percent"] = flt(iss / total_amt * 100, 1)

	pre_bank = list(PRE_BANK_RECEIVED) + list(PRE_BANK_ISSUED)
	week_start = add_days(today, -today.weekday())
	windows = [
		("maturing_today", _("Maturing Today"), today, today, add_days(today, -1), add_days(today, -1)),
		("maturing_week", _("Maturing This Week"), today, add_days(week_start, 6), add_days(week_start, -7), add_days(week_start, -1)),
		("maturing_month", _("Maturing This Month"), today, get_last_day(today), get_first_day(add_months(today, -1)), get_last_day(add_months(today, -1))),
	]
	for key, label, s, e, ps, pe in windows:
		cnt, amt = _window_kpi(f, s, e, pre_bank)
		pcnt, pamt = _window_kpi(f, ps, pe, list(OPEN_STATUSES) + ["Realized", "Cleared", "Dishonoured", "Returned", "Replaced"])
		kpis[key] = {"label": label, "count": cnt, "amount": amt, "prev_count": pcnt, "prev_amount": pamt, "change": _change(amt, pamt),
			"route": {"status": ["in", pre_bank], "maturity_date": ["between", [str(s), str(e)]]},
			"basis": _("Not yet deposited / presented"), "percent": None}
	ocnt, oamt = _window_kpi(f, "1900-01-01", add_days(today, -1), OVERDUE_STATUSES)
	kpis["overdue"] = {"label": _("Overdue Cheques"), "count": ocnt, "amount": oamt, "prev_count": None, "prev_amount": None,
		"change": None, "route": {"status": ["in", list(OVERDUE_STATUSES)], "maturity_date": ["<", str(today)]},
		"basis": _("Matured, still unresolved"), "percent": flt(oamt / kpis["outstanding"]["amount"] * 100, 1) if kpis["outstanding"]["amount"] else None}

	order = ["received", "issued", "custody", "deposited", "realized", "outstanding", "maturing_today", "maturing_week",
		"maturing_month", "overdue", "dishonoured", "cancelled"]
	return {
		"filters": {"from_date": str(f.from_date), "to_date": str(f.to_date), "company": f.get("company")},
		"currency": frappe.get_cached_value("Company", f.company, "default_currency") if f.get("company") else frappe.defaults.get_global_default("currency"),
		"kpis": {k: kpis[k] for k in order},
		"order": order,
		"charts": _charts(f, today),
		"upcoming": _upcoming(f, today),
	}


def _months(f):
	out, d = [], get_first_day(f.from_date)
	while d <= f.to_date and len(out) < 36:
		out.append(d.strftime("%Y-%m"))
		d = add_months(d, 1)
	return out


def _charts(f, today):
	params = {"from": f.from_date, "to": f.to_date}
	cond = _base_conditions(f, params)
	months = _months(f)
	labels = [getdate(m + "-01").strftime("%b %Y") for m in months]

	def monthly(sql_date_field, extra):
		rows = _q(f"""select date_format({sql_date_field}, '%%Y-%%m') m, transaction_type tt, count(*) cnt, sum(base_cheque_amount) amt
			from {T} where {cond} and docstatus = 1 and {sql_date_field} between %(from)s and %(to)s {extra}
			group by m, tt""", params)
		return rows

	posted = monthly("posting_date", "")
	def series(rows, tt, field):
		m = {(r.m, r.tt): r for r in rows}
		return [flt(m[(x, tt)][field]) if (x, tt) in m else 0 for x in months]

	cleared = monthly("clearance_date", "and status in ('Realized','Cleared')")
	dsh_params = dict(params)
	dsh_cond = _base_conditions(f, dsh_params)
	dsh_rows = _q(f"""select date_format(d.dishonour_date, '%%Y-%%m') m, d.dishonour_reason reason, count(*) cnt,
			sum({T}.base_cheque_amount) amt
		from `tabDishonoured Cheque` d join {T} on {T}.name = d.cheque
		where d.docstatus = 1 and d.dishonour_date between %(from)s and %(to)s and {dsh_cond}
		group by m, reason""", dsh_params)
	dsh_month = {}
	reasons = {}
	for r in dsh_rows:
		dsh_month.setdefault(r.m, [0, 0.0])
		dsh_month[r.m][0] += cint(r.cnt)
		dsh_month[r.m][1] += flt(r.amt)
		key = r.reason or _("Not specified")
		reasons.setdefault(key, [0, 0.0])
		reasons[key][0] += cint(r.cnt)
		reasons[key][1] += flt(r.amt)

	life = _q(f"""select status, count(*) cnt, sum(base_cheque_amount) amt from {T}
		where {cond} and docstatus in (1,2) and posting_date between %(from)s and %(to)s group by status""", params)
	life_map = {r.status: r for r in life}

	mparams = {"st": list(PRE_BANK_RECEIVED) + list(PRE_BANK_ISSUED), "today": today}
	mcond = _base_conditions(f, mparams, include_status=False)
	mat = _q(f"""select transaction_type tt, datediff(maturity_date, %(today)s) d, count(*) cnt, sum(base_cheque_amount) amt
		from {T} where {mcond} and docstatus = 1 and status in %(st)s and maturity_date between %(today)s and date_add(%(today)s, interval 90 day)
		group by tt, d""", mparams)
	buckets = {tt: [[0, 0.0] for _b in MATURITY_BUCKETS] for tt in ("Received", "Issued")}
	for r in mat:
		for i, (_l, lo, hi) in enumerate(MATURITY_BUCKETS):
			if lo <= cint(r.d) <= hi:
				buckets[r.tt][i][0] += cint(r.cnt)
				buckets[r.tt][i][1] += flt(r.amt)

	oparams = {"st": list(OPEN_STATUSES)}
	ocond = _base_conditions(f, oparams, include_status=False)
	def top(party_type, tt):
		return _q(f"""select party, max(party_name) party_name, count(*) cnt, sum(base_cheque_amount) amt,
				sum(case when maturity_date < curdate() and status in ('Received','In Custody','Expired','Issued','Delivered') then base_cheque_amount else 0 end) overdue
			from {T} where {ocond} and docstatus = 1 and status in %(st)s and party_type = '{party_type}' and transaction_type = '{tt}'
			group by party order by amt desc limit 10""", oparams)

	banks = _q(f"""select coalesce(nullif(bank, ''), %(ns)s) bank, count(*) cnt, sum(base_cheque_amount) amt from {T}
		where {cond} and docstatus = 1 and posting_date between %(from)s and %(to)s group by 1 order by amt desc limit 12""",
		dict(params, ns=_("Not set")))

	return {
		"received_vs_issued": {"labels": labels, "amount": {"Received": series(posted, "Received", "amt"), "Issued": series(posted, "Issued", "amt")},
			"count": {"Received": series(posted, "Received", "cnt"), "Issued": series(posted, "Issued", "cnt")}, "months": months},
		"lifecycle": [{"status": s, "count": cint(life_map[s].cnt), "amount": flt(life_map[s].amt)} for s in LIFECYCLE if s in life_map],
		"maturity": {"labels": [b[0] for b in MATURITY_BUCKETS],
			"Received": buckets["Received"], "Issued": buckets["Issued"], "ranges": [[b[1], b[2]] for b in MATURITY_BUCKETS]},
		"trends": {"labels": labels, "months": months, "Received": series(posted, "Received", "amt"), "Issued": series(posted, "Issued", "amt"),
			"Cleared": [flt(sum(flt(r.amt) for r in cleared if r.m == m)) for m in months],
			"Dishonoured": [flt(dsh_month.get(m, [0, 0])[1]) for m in months]},
		"customers": top("Customer", "Received"),
		"suppliers": top("Supplier", "Issued"),
		"banks": banks,
		"dishonour": {"reasons": [{"reason": k, "count": v[0], "amount": flt(v[1])} for k, v in sorted(reasons.items(), key=lambda x: -x[1][1])],
			"labels": labels, "months": months, "count": [dsh_month.get(m, [0, 0])[0] for m in months],
			"amount": [flt(dsh_month.get(m, [0, 0])[1]) for m in months]},
	}


def _upcoming(f, today):
	params = {"st": list(PRE_BANK_RECEIVED) + list(PRE_BANK_ISSUED) + ["Expired"]}
	cond = _base_conditions(f, params, include_status=False)
	return _q(f"""select name, transaction_type, party_name, cheque_no, bank, maturity_date, cheque_amount, currency,
			base_cheque_amount, status, datediff(maturity_date, curdate()) days
		from {T} where {cond} and docstatus = 1 and status in %(st)s and maturity_date <= date_add(curdate(), interval 30 day)
		order by maturity_date asc limit 25""", params)
