// Fibersoft PDC Management — shared helpers
frappe.provide("fibersoft_pdc");

fibersoft_pdc.STATUS_COLORS = {
	"Draft": "red", "Approved": "purple", "Received": "blue", "In Custody": "cyan", "Issued": "blue",
	"Delivered": "cyan", "Deposited": "orange", "Submitted for Clearance": "yellow", "Presented": "yellow",
	"Cleared": "green", "Realized": "green", "Dishonoured": "red", "Returned": "grey", "Replaced": "purple",
	"Cancelled": "grey", "Expired": "pink", "Partially Cleared": "yellow", "Partially Dishonoured": "orange",
	"Completed": "green", "Pending": "orange", "Follow-up": "yellow", "Recovered": "green", "Written Off": "grey",
	"Legal Action": "red", "Partially Recovered": "yellow", "High": "red", "Medium": "orange", "Low": "green",
	"Overdue": "red", "Urgent": "orange", "Soon": "yellow", "Planned": "blue",
};

fibersoft_pdc.color = (status) => fibersoft_pdc.STATUS_COLORS[status] || "grey";

fibersoft_pdc.pill = (status) => status
	? `<span class="pdc-pill pdc-${fibersoft_pdc.color(status)}">${frappe.utils.escape_html(__(status))}</span>`
	: "";

fibersoft_pdc.money = (v, ccy) => format_currency(v || 0, ccy || frappe.defaults.get_default("currency"));

fibersoft_pdc.compact = (v, ccy) => {
	const n = Math.abs(v || 0);
	const sign = (v || 0) < 0 ? "-" : "";
	const sym = ccy ? (frappe.boot.sysdefaults.currency_symbols?.[ccy] || ccy) : "";
	let out;
	if (n >= 1e9) out = (n / 1e9).toFixed(2) + "B";
	else if (n >= 1e6) out = (n / 1e6).toFixed(2) + "M";
	else if (n >= 1e3) out = (n / 1e3).toFixed(1) + "K";
	else out = n.toFixed(0);
	return `${sign}${sym ? sym + " " : ""}${out}`;
};

fibersoft_pdc.report_formatter = function (value, row, column, data, default_formatter) {
	const formatted = default_formatter(value, row, column, data);
	if (!data || value === null || value === undefined) return formatted;
	const f = column.fieldname;
	if (["status", "cheque_status", "new_status", "urgency", "risk_level", "recovery_status", "original_status"].includes(f)) {
		return fibersoft_pdc.pill(data[f]);
	}
	if (f === "bucket" && data.bucket === "Overdue") return `<span class="pdc-text-red">${formatted}</span>`;
	if (["days_overdue"].includes(f)) return `<b class="pdc-text-red">${formatted}</b>`;
	if (["days_to_maturity", "days"].includes(f) && value !== "") {
		if (value < 0) return `<b class="pdc-text-red">${formatted}</b>`;
		if (value <= 3) return `<b class="pdc-text-orange">${formatted}</b>`;
	}
	if (["net", "cumulative", "amount_change"].includes(f) && value < 0) return `<span class="pdc-text-red">${formatted}</span>`;
	if (["overdue", "overdue_amount"].includes(f) && value > 0) return `<span class="pdc-text-red">${formatted}</span>`;
	return formatted;
};

fibersoft_pdc.report_onload = function (report) {
	report.page.add_inner_button(__("PDC Dashboard"), () => frappe.set_route("pdc-dashboard"));
};

fibersoft_pdc.open_mapped = (method, frm) => frappe.model.open_mapped_doc({
	method: "fibersoft_pdc_management.pdc.api." + method, frm: frm,
});
