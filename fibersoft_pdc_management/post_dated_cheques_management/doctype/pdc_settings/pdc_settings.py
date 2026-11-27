import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from fibersoft_pdc_management.pdc.constants import METHOD_MEMO, METHOD_CLEARING, METHOD_ADVANCED

ACCOUNT_RULES = {
	"pdc_received_account": ("Asset",),
	"pdc_issued_account": ("Liability",),
	"pdc_clearing_account": ("Asset", "Liability"),
	"bank_charges_account": ("Expense",),
	"withholding_tax_account": ("Asset", "Liability", "Expense"),
	"dishonoured_cheque_account": ("Asset", "Liability"),
}
RESTRICTED_IMAGE_ROLES = ("PDC User", "PDC Data Entry", "PDC Read Only")


class PDCSettings(Document):
	def validate(self):
		self.validate_reminder_days()
		for row in [self] + list(self.account_mappings or []):
			company = row.get("company") or self.default_company
			for field, roots in ACCOUNT_RULES.items():
				acc = row.get(field)
				if not acc:
					continue
				a = frappe.db.get_value("Account", acc, ["root_type", "account_type", "is_group", "company"], as_dict=True)
				if not a:
					frappe.throw(_("Account {0} not found").format(acc))
				if a.is_group:
					frappe.throw(_("{0}: {1} is a group account").format(_(self.meta.get_label(field)), acc))
				if a.root_type not in roots:
					frappe.throw(_("{0} must be of type {1} (got {2})").format(_(self.meta.get_label(field)), "/".join(roots), a.root_type))
				if field in ("pdc_received_account", "pdc_issued_account", "pdc_clearing_account") and a.account_type in ("Receivable", "Payable", "Bank", "Cash"):
					frappe.throw(_("{0} should be a plain current asset/liability account, not {1}").format(acc, a.account_type))
				if field == "dishonoured_cheque_account" and a.account_type not in ("Receivable", "Payable"):
					frappe.throw(_("Dishonoured Cheques Account must be a Receivable or Payable account"))
				if row.get("company") and a.company != row.company:
					frappe.throw(_("Account {0} does not belong to company {1}").format(acc, row.company))
		seen = set()
		for r in self.account_mappings or []:
			key = (r.company, r.currency or "")
			if key in seen:
				frappe.throw(_("Duplicate account mapping for {0} {1}").format(r.company, r.currency or ""))
			seen.add(key)

	def validate_reminder_days(self):
		try:
			days = [int(x.strip()) for x in (self.maturity_reminder_days or "").split(",") if x.strip()]
		except ValueError:
			frappe.throw(_("Maturity Reminder Days must be numbers separated by commas, e.g. 7,3,1,0"))
		if any(d < 0 for d in days):
			frappe.throw(_("Maturity Reminder Days cannot be negative"))
		self.maturity_reminder_days = ",".join(str(d) for d in sorted(set(days), reverse=True))

	def on_update(self):
		from fibersoft_pdc_management.pdc.utils import clear_settings_cache
		clear_settings_cache()
		apply_image_restriction(cint(self.restrict_cheque_images))


def apply_image_restriction(restrict):
	"""Cheque images live on permission level 1; toggle level-1 access for general roles."""
	from frappe.permissions import add_permission, setup_custom_perms, update_permission_property
	doctype = "Post Dated Cheque"
	if restrict:
		setup_custom_perms(doctype)
		for name in frappe.get_all("Custom DocPerm", {"parent": doctype, "permlevel": 1,
				"role": ["in", list(RESTRICTED_IMAGE_ROLES)]}, pluck="name"):
			frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True, force=True)
	elif frappe.db.exists("Custom DocPerm", {"parent": doctype}):
		for role in RESTRICTED_IMAGE_ROLES:
			if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 1}):
				add_permission(doctype, role, 1)
				if role != "PDC Read Only":
					update_permission_property(doctype, role, 1, "write", 1)
	frappe.clear_cache(doctype=doctype)


@frappe.whitelist()
def get_method_guide():
	return METHOD_GUIDE


METHOD_GUIDE = {
	METHOD_MEMO: "No ledger entry until the bank actually realizes the cheque. On realization one entry debits the bank "
		"and credits the party against the allocated invoices. Invoices stay outstanding while the cheque is in hand. "
		"Simplest; balance sheet does not show cheques in hand.",
	METHOD_CLEARING: "On receipt the party is credited against the allocated invoices and the cheque value moves to the "
		"PDC Received (Cheques in Hand) asset; on realization PDC Received is transferred to the bank. Issued cheques mirror "
		"this through PDC Payable. Invoices show as covered by a cheque, cheques in hand are visible on the balance sheet.",
	METHOD_ADVANCED: "Same as the clearing method, plus a deposit stage: on deposit PDC Received moves to the Cheques "
		"Clearing account (in transit), and on realization Clearing moves to the bank. For issued cheques, presentation moves "
		"PDC Payable to Clearing. Gives exact visibility of cheques in hand vs. in transit.",
}
