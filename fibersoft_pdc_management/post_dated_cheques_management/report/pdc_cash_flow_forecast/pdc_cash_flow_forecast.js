// Fibersoft PDC Management

frappe.query_reports["PDC Cash Flow Forecast"] = {
	filters: [
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")},
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), 3), reqd: 1},
		{fieldname: "periodicity", label: __("Periodicity"), fieldtype: "Select", options: ["Daily", "Weekly", "Monthly"], default: "Weekly"},
		{fieldname: "opening_balance", label: __("Opening Bank Balance"), fieldtype: "Currency"},
		{fieldname: "include_overdue", label: __("Carry Overdue into First Period"), fieldtype: "Check", default: 1},
		{fieldname: "bank", label: __("Bank"), fieldtype: "Link", options: "Bank"},
		{fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency"}
	],
	formatter: (value, row, column, data, default_formatter) => fibersoft_pdc.report_formatter(value, row, column, data, default_formatter),
	onload: (report) => fibersoft_pdc.report_onload(report),
};
