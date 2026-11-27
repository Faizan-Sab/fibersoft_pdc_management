// Fibersoft PDC Management

frappe.query_reports["Upcoming Maturity Report"] = {
	filters: [
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")},
		{fieldname: "days", label: __("Days Ahead"), fieldtype: "Int", default: 90},
		{fieldname: "transaction_type", label: __("Transaction Type"), fieldtype: "Select", options: ["", "Received", "Issued"]},
		{fieldname: "party_type", label: __("Party Type"), fieldtype: "Select", options: ["", "Customer", "Supplier", "Employee", "Shareholder", "Other"]},
		{fieldname: "party", label: __("Party"), fieldtype: "Dynamic Link", options: "party_type", depends_on: "eval:doc.party_type && doc.party_type != 'Other'"},
		{fieldname: "bank", label: __("Bank"), fieldtype: "Link", options: "Bank"},
		{fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency"},
		{fieldname: "include_overdue", label: __("Include Overdue"), fieldtype: "Check", default: 1},
		{fieldname: "include_in_bank", label: __("Include Deposited / Presented"), fieldtype: "Check"}
	],
	formatter: (value, row, column, data, default_formatter) => fibersoft_pdc.report_formatter(value, row, column, data, default_formatter),
	onload: (report) => fibersoft_pdc.report_onload(report),
};
