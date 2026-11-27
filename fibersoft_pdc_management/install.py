"""Install / migrate / uninstall routines."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from fibersoft_pdc_management.pdc.constants import PDC_ROLES, DEFAULT_ACTION_ROLES

JE_FIELDS = {
	"Journal Entry": [
		{"fieldname": "pdc_section", "fieldtype": "Section Break", "label": "Post Dated Cheque", "insert_after": "user_remark",
		 "collapsible": 1, "depends_on": "eval:doc.pdc_cheque"},
		{"fieldname": "pdc_cheque", "fieldtype": "Link", "label": "PDC Cheque", "options": "Post Dated Cheque",
		 "insert_after": "pdc_section", "read_only": 1, "no_copy": 1, "search_index": 1, "in_standard_filter": 1},
		{"fieldname": "pdc_event", "fieldtype": "Data", "label": "PDC Event", "insert_after": "pdc_cheque", "read_only": 1, "no_copy": 1},
		{"fieldname": "pdc_reversed", "fieldtype": "Check", "label": "Reversed by PDC", "insert_after": "pdc_event",
		 "read_only": 1, "no_copy": 1, "allow_on_submit": 1},
		{"fieldname": "pdc_cb", "fieldtype": "Column Break", "insert_after": "pdc_reversed"},
		{"fieldname": "pdc_reference_doctype", "fieldtype": "Link", "label": "PDC Document Type", "options": "DocType",
		 "insert_after": "pdc_cb", "read_only": 1, "no_copy": 1},
		{"fieldname": "pdc_reference_name", "fieldtype": "Dynamic Link", "label": "PDC Document",
		 "options": "pdc_reference_doctype", "insert_after": "pdc_reference_doctype", "read_only": 1, "no_copy": 1, "search_index": 1},
		{"fieldname": "pdc_reversal_of", "fieldtype": "Small Text", "label": "Reverses Entries", "insert_after": "pdc_reference_name",
		 "read_only": 1, "no_copy": 1},
	]
}


def before_install():
	create_roles()


def after_install():
	create_roles()
	setup()
	frappe.db.commit()


def after_migrate():
	create_roles()
	setup()


def setup():
	create_custom_fields(JE_FIELDS, update=True)
	setup_settings()
	add_indexes()


def create_roles():
	for role in PDC_ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


def setup_settings():
	s = frappe.get_single("PDC Settings")
	changed = False
	meta = frappe.get_meta("PDC Settings")
	for df in meta.fields:
		if df.default and s.get(df.fieldname) in (None, "") and df.fieldtype not in ("Table", "Section Break", "Column Break"):
			s.set(df.fieldname, df.default)
			changed = True
	if not s.action_permissions:
		for action, roles in DEFAULT_ACTION_ROLES.items():
			for role in roles:
				if frappe.db.exists("Role", role):
					s.append("action_permissions", {"action": action, "role": role})
		changed = True
	if not s.default_company:
		s.default_company = frappe.defaults.get_global_default("company")
		changed = changed or bool(s.default_company)
	if changed:
		s.flags.ignore_mandatory = True
		s.flags.ignore_validate = True
		s.flags.ignore_permissions = True
		s.save()


def add_indexes():
	for cols in (["company", "transaction_type", "status"], ["party_type", "party"], ["maturity_date", "status"],
			["cheque_no", "company"]):
		frappe.db.add_index("Post Dated Cheque", cols)
	frappe.db.add_index("PDC Invoice Allocation", ["reference_doctype", "reference_name"])
	frappe.db.add_index("PDC Event", ["cheque", "event_time"])


def before_uninstall():
	if frappe.db.exists("DocType", "Post Dated Cheque") and frappe.db.count("Post Dated Cheque", {"docstatus": 1}):
		print("NOTE: Submitted cheques exist. Their Journal Entries remain in the ledger after uninstall; "
			"only the PDC tracking documents and the PDC reference fields on Journal Entry are removed.")
	for dt, fields in JE_FIELDS.items():
		for f in fields:
			name = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": f["fieldname"]})
			if name:
				frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
	frappe.db.commit()
