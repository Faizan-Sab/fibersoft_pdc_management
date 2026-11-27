"""Shared helpers: settings, accounts, permissions, status changes and event log."""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime, getdate, nowdate

from fibersoft_pdc_management.pdc.constants import (
	ACTIONS, DEFAULT_ACTION_ROLES, METHOD_MEMO, TRANSITIONS, RECEIVED, ISSUED,
)

PDC = "Post Dated Cheque"


# ------------------------------------------------------------------ settings
def get_settings():
	"""Request-local settings (cleared whenever PDC Settings is saved)."""
	cached = getattr(frappe.local, "pdc_settings", None)
	if cached is None:
		cached = frappe.get_single("PDC Settings")
		frappe.local.pdc_settings = cached
	return cached


def clear_settings_cache():
	frappe.local.pdc_settings = None


def get_accounting_method(cheque=None):
	"""Accounting method in force for a cheque.  Security cheques are always memo-only:
	they are a guarantee, not a payment."""
	if cheque is not None:
		if cheque.get("accounting_method"):
			return cheque.accounting_method
		if cheque.get("purpose") == "Security Cheque":
			return METHOD_MEMO
	return get_settings().accounting_method or METHOD_MEMO


ACCOUNT_KEYS = (
	"pdc_received_account", "pdc_issued_account", "pdc_clearing_account", "bank_charges_account",
	"withholding_tax_account", "dishonoured_cheque_account", "cost_center",
)


def get_pdc_accounts(company, currency=None):
	"""Resolve PDC ledger accounts: exact company+currency mapping, then company mapping,
	then the default accounts on PDC Settings (only when they belong to the company)."""
	settings = get_settings()
	out = frappe._dict({k: None for k in ACCOUNT_KEYS})
	rows = [r for r in settings.get("account_mappings") or [] if r.company == company]
	exact = [r for r in rows if currency and r.currency == currency]
	generic = [r for r in rows if not r.currency]
	ccy_rows = [r for r in rows if r.currency == company_currency(company)]
	for source in (exact[:1] + generic[:1] + ccy_rows[:1] + rows[:1]):
		for k in ACCOUNT_KEYS:
			if not out[k] and source.get(k):
				out[k] = source.get(k)
	for k in ACCOUNT_KEYS:
		if out[k]:
			continue
		val = settings.get("default_cost_center" if k == "cost_center" else k)
		if val:
			doctype = "Cost Center" if k == "cost_center" else "Account"
			if frappe.db.get_value(doctype, val, "company") == company:
				out[k] = val
	if not out.cost_center:
		out.cost_center = frappe.get_cached_value("Company", company, "cost_center")
	return out


def require_account(accounts, key, company):
	acc = accounts.get(key)
	if not acc:
		label = frappe.get_meta("PDC Settings").get_label(key)
		frappe.throw(_("Please set <b>{0}</b> for company {1} in PDC Settings.").format(_(label), company),
			title=_("PDC Account Missing"))
	return acc


def get_party_account(party_type, party, company):
	if not party or party_type == "Other":
		return None
	from erpnext.accounts.party import get_party_account as _gpa
	try:
		return _gpa(party_type, party, company)
	except Exception:
		return None


def get_party_name(party_type, party):
	if not party or party_type == "Other":
		return None
	field = {"Customer": "customer_name", "Supplier": "supplier_name", "Employee": "employee_name",
		"Shareholder": "title"}.get(party_type)
	return frappe.db.get_value(party_type, party, field) if field else party


def company_currency(company):
	return frappe.get_cached_value("Company", company, "default_currency")


def money(value, currency=None):
	return flt(value, 2)


# ------------------------------------------------------------------ permissions
def user_roles(user=None):
	return set(frappe.get_roles(user or frappe.session.user))


def action_roles(action):
	settings = get_settings()
	roles = {r.role for r in settings.get("action_permissions") or [] if r.action == action}
	if not roles:
		roles = set(DEFAULT_ACTION_ROLES.get(action, ()))
	return roles


def can_perform(action, user=None):
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = user_roles(user)
	if "System Manager" in roles:
		return True
	return bool(roles & action_roles(action))


def check_action(action):
	if not can_perform(action):
		frappe.throw(_("You are not permitted to perform the action <b>{0}</b> on cheques. Allowed roles: {1}").format(
			_(action), ", ".join(sorted(action_roles(action))) or "-"), frappe.PermissionError)


def allowed_actions(user=None):
	return [a for a in ACTIONS if can_perform(a, user)]


def check_bank_account_allowed(bank_account):
	"""Enforce 'Restrict Bank Account Visibility'."""
	if not bank_account or not cint(get_settings().restrict_bank_account_visibility):
		return
	if frappe.session.user == "Administrator" or "System Manager" in user_roles() or "PDC Manager" in user_roles():
		return
	if bank_account not in get_allowed_bank_accounts():
		frappe.throw(_("You are not permitted to use Bank Account {0}.").format(bank_account), frappe.PermissionError)


def get_allowed_bank_accounts(user=None):
	user = user or frappe.session.user
	return frappe.get_all("User Permission", filters={"user": user, "allow": "Bank Account"}, pluck="for_value")


# ------------------------------------------------------------------ status & event log
def set_status(cheque, new_status, event, reference=None, journal_entry=None, remarks=None, amount=None,
		update=None, validate=True):
	"""Single gateway for every lifecycle change of a cheque.  Validates the transition,
	updates fields, and writes a permanent PDC Event."""
	if isinstance(cheque, str):
		cheque = frappe.get_doc(PDC, cheque)
	old = cheque.status
	if validate and old != new_status:
		allowed = TRANSITIONS.get(cheque.transaction_type, {}).get(old, ())
		if new_status not in allowed:
			frappe.throw(_("Cheque {0} cannot move from <b>{1}</b> to <b>{2}</b>.").format(
				cheque.name, _(old), _(new_status)), title=_("Invalid Cheque Status Change"))
	values = dict(update or {})
	if old != new_status:
		values["previous_status"] = old
	values["status"] = new_status
	cheque.db_set(values, notify=True)
	log_event(cheque, event, old, new_status, reference=reference, journal_entry=journal_entry,
		remarks=remarks, amount=amount if amount is not None else cheque.cheque_amount)
	return cheque


def log_event(cheque, event, from_status=None, to_status=None, reference=None, journal_entry=None,
		remarks=None, amount=None):
	ev = frappe.get_doc({
		"doctype": "PDC Event",
		"cheque": cheque.name,
		"company": cheque.company,
		"event": event,
		"from_status": from_status,
		"to_status": to_status,
		"event_time": now_datetime(),
		"user": frappe.session.user,
		"reference_doctype": reference.doctype if reference else None,
		"reference_name": reference.name if reference else None,
		"journal_entry": journal_entry,
		"amount": amount,
		"remarks": remarks,
	})
	ev.flags.ignore_permissions = True
	ev.insert()
	return ev


# ------------------------------------------------------------------ approvals
APPROVAL_SETTING = {
	("Post Dated Cheque", RECEIVED): "require_approval_receipt",
	("Post Dated Cheque", ISSUED): "require_approval_issuance",
	("Cheque Deposit", None): "require_approval_deposit",
	("Cheque Clearance", None): "require_approval_clearance",
	("Dishonoured Cheque", None): "require_approval_dishonour",
}


def approval_required(doc):
	key = (doc.doctype, doc.get("transaction_type") if doc.doctype == PDC else None)
	field = APPROVAL_SETTING.get(key)
	return bool(field and cint(get_settings().get(field)))


def validate_approval(doc):
	if doc.flags.get("ignore_pdc_approval"):
		return
	if approval_required(doc) and not doc.get("approved_by"):
		frappe.throw(_("{0} {1} must be approved before it can be submitted.").format(_(doc.doctype), doc.name),
			title=_("Approval Required"))


def validate_cancel_permission(doc):
	settings = get_settings()
	if cint(settings.only_authorized_cancel):
		check_action("Cancel")


def days_between(d1, d2):
	return (getdate(d1) - getdate(d2)).days


def today():
	return getdate(nowdate())
