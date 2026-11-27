// Fibersoft PDC Management

frappe.query_reports["Supplier-wise PDC Obligations"] = {
	filters: [
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")},
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -3)},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), 3)},
		{fieldname: "party", label: __("Party"), fieldtype: "Dynamic Link", options: "party_type", depends_on: "eval:doc.party_type && doc.party_type != 'Other'"},
		{fieldname: "company_bank_account", label: __("Company Bank Account"), fieldtype: "Link", options: "Bank Account"},
		{fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency"},
		{fieldname: "upcoming_days", label: __("Upcoming Window (Days)"), fieldtype: "Int", default: 30}
	],
	formatter: (value, row, column, data, default_formatter) => fibersoft_pdc.report_formatter(value, row, column, data, default_formatter),
	onload: (report) => fibersoft_pdc.report_onload(report),
};
