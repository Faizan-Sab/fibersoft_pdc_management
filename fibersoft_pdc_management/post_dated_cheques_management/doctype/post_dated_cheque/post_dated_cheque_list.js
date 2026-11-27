// Fibersoft PDC Management — cheque list
frappe.listview_settings["Post Dated Cheque"] = {
	add_fields: ["status", "transaction_type", "maturity_date", "cheque_amount", "currency", "docstatus"],
	has_indicator_for_draft: 1,
	get_indicator(doc) {
		let label = __(doc.status);
		const open = ["Received", "In Custody", "Issued", "Delivered"].includes(doc.status);
		if (open && doc.maturity_date && doc.maturity_date < frappe.datetime.get_today()) {
			return [__("{0} · Overdue", [label]), "red", "status,=," + doc.status];
		}
		return [label, fibersoft_pdc.color(doc.status), "status,=," + doc.status];
	},
	formatters: {
		maturity_date(value, df, doc) {
			if (!value) return "";
			const open = ["Received", "In Custody", "Issued", "Delivered"].includes(doc.status);
			const d = frappe.datetime.get_day_diff(value, frappe.datetime.get_today());
			const txt = frappe.datetime.str_to_user(value);
			if (open && d < 0) return `<span class="pdc-text-red bold">${txt}</span>`;
			if (open && d <= 3) return `<span class="pdc-text-orange bold">${txt}</span>`;
			return txt;
		},
	},
	onload(listview) {
		listview.page.add_inner_button(__("New Received Cheque"), () => frappe.new_doc("Post Dated Cheque", { transaction_type: "Received", party_type: "Customer" }));
		listview.page.add_inner_button(__("New Issued Cheque"), () => frappe.new_doc("Post Dated Cheque", { transaction_type: "Issued", party_type: "Supplier" }));
		listview.page.add_inner_button(__("Dashboard"), () => frappe.set_route("pdc-dashboard"));
		listview.page.add_inner_button(__("Create Deposit Batch"), () => frappe.new_doc("Cheque Deposit"), __("Create"));
		listview.page.add_inner_button(__("Record Clearance"), () => frappe.new_doc("Cheque Clearance"), __("Create"));
		listview.page.add_inner_button(__("Record Dishonour"), () => frappe.new_doc("Dishonoured Cheque"), __("Create"));
	},
};
