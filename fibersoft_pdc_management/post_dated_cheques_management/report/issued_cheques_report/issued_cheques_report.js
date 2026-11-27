// Fibersoft PDC Management

frappe.query_reports["Issued Cheques Report"] = {
	filters: [
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")},
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -3)},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), 3)},
		{fieldname: "date_based_on", label: __("Date Based On"), fieldtype: "Select", options: ["Posting Date", "Cheque Date", "Maturity Date"], default: "Posting Date"},
		{fieldname: "group_by", label: __("View"), fieldtype: "Select", options: ["Detail", "Supplier-wise", "Bank-wise", "Date-wise", "Status-wise", "Maturity-wise"], default: "Detail"},
		{fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier"},
		{fieldname: "company_bank_account", label: __("Company Bank Account"), fieldtype: "Link", options: "Bank Account"},
		{fieldname: "bank", label: __("Bank"), fieldtype: "Link", options: "Bank"},
		{fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Draft", "Approved", "Received", "In Custody", "Issued", "Delivered", "Deposited", "Submitted for Clearance", "Presented", "Cleared", "Realized", "Dishonoured", "Returned", "Replaced", "Cancelled", "Expired"]},
		{fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency"},
		{fieldname: "upcoming_only", label: __("Upcoming Obligations Only"), fieldtype: "Check"}
	],
	formatter: (value, row, column, data, default_formatter) => fibersoft_pdc.report_formatter(value, row, column, data, default_formatter),
	onload: (report) => fibersoft_pdc.report_onload(report),
};
