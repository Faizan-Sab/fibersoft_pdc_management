"""Scheduled jobs and alerts: maturity reminders, overdue alerts, expiry, dishonour alerts, daily summary."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate, now_datetime, fmt_money, get_url_to_form

from fibersoft_pdc_management.pdc.constants import OPEN_STATUSES, OVERDUE_STATUSES, RECEIVED
from fibersoft_pdc_management.pdc.utils import get_settings, set_status

PDC = "Post Dated Cheque"
PRE_BANK = ("Received", "In Custody", "Issued", "Delivered")


def refresh_days_to_maturity():
	frappe.db.sql("""update `tabPost Dated Cheque` set days_to_maturity = datediff(maturity_date, curdate())
		where docstatus < 2 and status in %(s)s""", {"s": list(OPEN_STATUSES) + ["Draft", "Approved"]})
	frappe.db.commit()


def daily_jobs():
	refresh_days_to_maturity()
	for job in (mark_expired, send_maturity_reminders, send_overdue_alerts, send_daily_summary):
		try:
			job()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"PDC daily job failed: {job.__name__}")


# ------------------------------------------------------------------ helpers
def _already_sent(key):
	return frappe.db.exists("PDC Reminder Log", {"reminder_key": key})


def _mark_sent(key, rtype, cheque=None, recipients=None):
	frappe.get_doc({"doctype": "PDC Reminder Log", "reminder_key": key, "reminder_type": rtype, "cheque": cheque,
		"sent_on": now_datetime(), "recipients": ", ".join(sorted(recipients or []))}).insert(ignore_permissions=True)


def _users_with_roles(roles):
	if not roles:
		return set()
	return set(frappe.get_all("Has Role", filters={"role": ["in", list(roles)], "parenttype": "User"},
		pluck="parent", distinct=True)) & set(frappe.get_all("User", {"enabled": 1, "user_type": "System User"}, pluck="name"))


def _extra_recipients():
	text = get_settings().notification_recipients or ""
	return {x.strip() for x in text.replace(",", "\n").splitlines() if x.strip()}


def _recipients_for(cheque):
	users = {u for u in (cheque.responsible_user, cheque.current_custodian, cheque.owner) if u and u not in ("Administrator", "Guest")}
	return users | _extra_recipients()


def notify(recipients, subject, message, doctype=None, name=None):
	settings = get_settings()
	if not cint(settings.enable_notifications):
		return
	users = {r for r in recipients if frappe.db.exists("User", r)}
	emails = {r for r in recipients if "@" in r and not frappe.db.exists("User", r)}
	if users:
		try:
			from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
			enqueue_create_notification(list(users), {"type": "Alert", "document_type": doctype, "document_name": name,
				"subject": subject, "email_content": message, "from_user": "Administrator"})
		except Exception:
			frappe.log_error(title="PDC notification log failed")
	if cint(settings.enable_email_alerts) and frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}):
		to = list(emails | {frappe.db.get_value("User", u, "email") for u in users} - {None, ""})
		if to:
			try:
				frappe.sendmail(recipients=to, subject=subject, message=message, reference_doctype=doctype,
					reference_name=name)
			except Exception:
				# an alert must never block a financial transaction
				frappe.log_error(title="PDC alert email could not be queued")


def _cheque_line(c):
	return "{0} &middot; {1} &middot; {2} &middot; {3} &middot; {4}".format(
		frappe.bold(c.cheque_no), c.party_name or "", fmt_money(c.cheque_amount, currency=c.currency),
		frappe.format(c.maturity_date, {"fieldtype": "Date"}), _(c.status))


def _assign(cheque, description, date):
	if not cint(get_settings().create_todo_for_reminders) or not cheque.responsible_user:
		return
	try:
		from frappe.desk.form.assign_to import add
		add({"assign_to": [cheque.responsible_user], "doctype": PDC, "name": cheque.name, "date": date, "description": description})
	except Exception:
		pass  # already assigned


# ------------------------------------------------------------------ jobs
def mark_expired():
	days = cint(get_settings().cheque_validity_days)
	if not days:
		return
	limit = add_days(nowdate(), -days)
	for name in frappe.get_all(PDC, filters={"docstatus": 1, "status": ["in", list(PRE_BANK)], "cheque_date": ["<", limit]}, pluck="name"):
		set_status(name, "Expired", "Expired", remarks=_("Cheque older than {0} days from cheque date").format(days))


def reminder_days():
	return sorted({cint(x) for x in (get_settings().maturity_reminder_days or "7,3,1,0").split(",") if x.strip() != ""}, reverse=True)


def send_maturity_reminders():
	today = getdate(nowdate())
	for d in reminder_days():
		target = add_days(today, d)
		rows = frappe.get_all(PDC, filters={"docstatus": 1, "status": ["in", list(PRE_BANK)], "maturity_date": target},
			fields=["name", "cheque_no", "party_name", "cheque_amount", "currency", "maturity_date", "status", "responsible_user",
				"current_custodian", "owner", "transaction_type"])
		for c in rows:
			key = f"{c.name}:M{d}:{c.maturity_date}"
			if _already_sent(key):
				continue
			when = _("today") if d == 0 else _("in {0} day(s)").format(d)
			action = _("deposit") if c.transaction_type == RECEIVED else _("ensure funds for")
			subject = _("PDC {0} matures {1}").format(c.cheque_no, when)
			msg = _("Cheque {0} matures {1}. Please {2} it.").format(_cheque_line(c), when, action) + \
				"<br><a href='{0}'>{1}</a>".format(get_url_to_form(PDC, c.name), _("Open cheque"))
			recipients = _recipients_for(c)
			notify(recipients, subject, msg, PDC, c.name)
			_assign(c, subject, c.maturity_date)
			_mark_sent(key, f"Maturity -{d}", c.name, recipients)


def send_overdue_alerts():
	today = getdate(nowdate())
	rows = frappe.get_all(PDC, filters={"docstatus": 1, "status": ["in", list(OVERDUE_STATUSES)], "maturity_date": ["<", today]},
		fields=["name", "cheque_no", "party_name", "cheque_amount", "currency", "maturity_date", "status", "responsible_user",
			"current_custodian", "owner"])
	finance = _users_with_roles(["PDC Manager", "Accounts Manager"])
	for c in rows:
		key = f"{c.name}:OVERDUE:{c.maturity_date}"
		if _already_sent(key):
			continue
		subject = _("Overdue PDC {0} — unresolved after maturity").format(c.cheque_no)
		msg = _("Cheque {0} passed its maturity date and has not been deposited, cleared or resolved.").format(_cheque_line(c)) + \
			"<br><a href='{0}'>{1}</a>".format(get_url_to_form(PDC, c.name), _("Open cheque"))
		recipients = _recipients_for(c) | finance
		notify(recipients, subject, msg, PDC, c.name)
		_mark_sent(key, "Overdue", c.name, recipients)


def send_dishonour_alert(dishonour, cheque):
	key = f"{cheque.name}:DISHONOUR:{dishonour.name}"
	if _already_sent(key):
		return
	roles = [r.strip() for r in (get_settings().dishonour_alert_roles or "").splitlines() if r.strip()]
	recipients = _users_with_roles(roles) | _recipients_for(cheque)
	if dishonour.responsible_user:
		recipients.add(dishonour.responsible_user)
	subject = _("Cheque {0} of {1} dishonoured").format(cheque.cheque_no, cheque.party_name)
	msg = _("Cheque {0} was dishonoured on {1}. Reason: {2}.").format(_cheque_line(cheque),
		frappe.format(dishonour.dishonour_date, {"fieldtype": "Date"}), _(dishonour.dishonour_reason or "-")) + \
		"<br><a href='{0}'>{1}</a>".format(get_url_to_form("Dishonoured Cheque", dishonour.name), _("Open dishonour record"))
	notify(recipients, subject, msg, "Dishonoured Cheque", dishonour.name)
	_mark_sent(key, "Dishonour", cheque.name, recipients)


def build_daily_summary(company=None):
	today = getdate(nowdate())
	base = {"docstatus": 1}
	if company:
		base["company"] = company
	fields = ["name", "cheque_no", "party_name", "cheque_amount", "currency", "maturity_date", "status", "transaction_type"]

	def q(extra):
		f = dict(base)
		f.update(extra)
		return frappe.get_all(PDC, filters=f, fields=fields, order_by="maturity_date asc", limit_page_length=200)

	return {
		_("Maturing Today"): q({"status": ["in", list(PRE_BANK)], "maturity_date": today}),
		_("Next 7 Days"): q({"status": ["in", list(PRE_BANK)], "maturity_date": ["between", [add_days(today, 1), add_days(today, 7)]]}),
		_("Overdue"): q({"status": ["in", list(OVERDUE_STATUSES)], "maturity_date": ["<", today]}),
		_("Outstanding Received"): q({"transaction_type": "Received", "status": ["in", list(OPEN_STATUSES)]}),
		_("Upcoming Issued"): q({"transaction_type": "Issued", "status": ["in", ["Issued", "Delivered", "Presented"]],
			"maturity_date": ["between", [today, add_days(today, 30)]]}),
		_("Recently Dishonoured"): q({"status": "Dishonoured", "dishonour_date": [">=", add_days(today, -7)]}),
	}


def send_daily_summary():
	settings = get_settings()
	if not cint(settings.enable_daily_summary):
		return
	key = f"SUMMARY:{nowdate()}"
	if _already_sent(key):
		return
	data = build_daily_summary()
	if not any(data.values()):
		_mark_sent(key, "Daily Summary", None, [])
		return
	html = ["<h3>{0} — {1}</h3>".format(_("Daily PDC Summary"), frappe.format(nowdate(), {"fieldtype": "Date"}))]
	for title, rows in data.items():
		total = sum(flt(r.cheque_amount) for r in rows)
		html.append("<h4>{0} ({1}) — {2}</h4>".format(title, len(rows), fmt_money(total)))
		if rows:
			html.append("<table border='1' cellpadding='4' style='border-collapse:collapse;font-size:12px'>")
			html.append("<tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>".format(
				_("Cheque"), _("Party"), _("Amount"), _("Maturity"), _("Status")))
			for r in rows[:50]:
				html.append("<tr><td><a href='{0}'>{1}</a></td><td>{2}</td><td style='text-align:right'>{3}</td><td>{4}</td><td>{5}</td></tr>".format(
					get_url_to_form(PDC, r.name), r.cheque_no, r.party_name or "", fmt_money(r.cheque_amount, currency=r.currency),
					frappe.format(r.maturity_date, {"fieldtype": "Date"}), _(r.status)))
			html.append("</table>")
	recipients = _users_with_roles(["PDC Manager", "Accounts Manager"]) | _extra_recipients()
	notify(recipients, _("Daily PDC Summary — {0}").format(nowdate()), "".join(html))
	_mark_sent(key, "Daily Summary", None, recipients)
