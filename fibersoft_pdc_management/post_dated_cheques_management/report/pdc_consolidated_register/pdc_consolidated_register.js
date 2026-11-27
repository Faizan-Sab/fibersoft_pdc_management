// Fibersoft PDC Management

frappe.query_reports["PDC Consolidated Register"] = {
	filters: [
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")},
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -3)},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), 3)},
		{fieldname: "date_based_on", label: __("Date Based On"), fieldtype: "Select", options: ["Posting Date", "Cheque Date", "Maturity Date"], default: "Posting Date"},
		{fieldname: "transaction_type", label: __("Transaction Type"), fieldtype: "Select", options: ["", "Received", "Issued"]},
		{fieldname: "party_type", label: __("Party Type"), fieldtype: "Select", options: ["", "Customer", "Supplier", "Employee", "Shareholder", "Other"]},
		{fieldname: "party", label: __("Party"), fieldtype: "Dynamic Link", options: "party_type", depends_on: "eval:doc.party_type && doc.party_type != 'Other'"},
		{fieldname: "bank", label: __("Bank"), fieldtype: "Link", options: "Bank"},
		{fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Draft", "Approved", "Received", "In Custody", "Issued", "Delivered", "Deposited", "Submitted for Clearance", "Presented", "Cleared", "Realized", "Dishonoured", "Returned", "Replaced", "Cancelled", "Expired"]},
		{fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency"},
		{fieldname: "include_cancelled", label: __("Include Cancelled"), fieldtype: "Check"}
	],
	formatter: (value, row, column, data, default_formatter) => fibersoft_pdc.report_formatter(value, row, column, data, default_formatter),
	onload: (report) => fibersoft_pdc.report_onload(report),
};
