// Fibersoft PDC Management

frappe.query_reports["Dishonoured Cheques Report"] = {
	filters: [
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")},
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -3)},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), 3)},
		{fieldname: "transaction_type", label: __("Transaction Type"), fieldtype: "Select", options: ["", "Received", "Issued"]},
		{fieldname: "party_type", label: __("Party Type"), fieldtype: "Select", options: ["", "Customer", "Supplier", "Employee", "Shareholder", "Other"]},
		{fieldname: "party", label: __("Party"), fieldtype: "Dynamic Link", options: "party_type", depends_on: "eval:doc.party_type && doc.party_type != 'Other'"},
		{fieldname: "bank", label: __("Bank"), fieldtype: "Link", options: "Bank"},
		{fieldname: "dishonour_reason", label: __("Reason"), fieldtype: "Select", options: ["", "Insufficient Funds", "Account Closed", "Signature Mismatch", "Payment Stopped", "Invalid Cheque", "Other"]},
		{fieldname: "recovery_status", label: __("Recovery Status"), fieldtype: "Select", options: ["", "Pending", "Follow-up", "Partially Recovered", "Recovered", "Replaced", "Returned", "Written Off", "Legal Action"]},
		{fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency"}
	],
	formatter: (value, row, column, data, default_formatter) => fibersoft_pdc.report_formatter(value, row, column, data, default_formatter),
	onload: (report) => fibersoft_pdc.report_onload(report),
};
