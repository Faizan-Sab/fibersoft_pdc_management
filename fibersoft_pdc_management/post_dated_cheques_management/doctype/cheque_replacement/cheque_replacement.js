// Fibersoft PDC Management — Cheque Replacement
frappe.ui.form.on("Cheque Replacement", {
	setup(frm) {
		frm.set_query("original_cheque", () => ({ filters: { docstatus: 1, status: ["in", ["Received", "In Custody", "Issued", "Delivered", "Dishonoured", "Expired"]] } }));
		frm.set_query("new_company_bank_account", () => ({ query: "fibersoft_pdc_management.pdc.api.bank_account_query", filters: { company: frm.doc.company } }));
	},
	refresh(frm) {
		frm.toggle_display("new_company_bank_account", frm.doc.transaction_type === "Issued");
		if (frm.doc.docstatus === 1 && frm.doc.new_cheque) {
			frm.add_custom_button(__("Open Replacement Cheque"), () => frappe.set_route("Form", "Post Dated Cheque", frm.doc.new_cheque));
		}
	},
	original_cheque(frm) {
		if (!frm.doc.original_cheque || frm.doc.docstatus) return;
		frappe.db.get_value("Post Dated Cheque", frm.doc.original_cheque, ["bank", "bank_branch", "bank_account_no", "account_title", "cheque_amount",
			"company_bank_account", "instrument_type", "status"]).then((r) => {
			const c = r.message || {};
			frm.set_value({ new_bank: c.bank, new_bank_branch: c.bank_branch, new_bank_account_no: c.bank_account_no, new_account_title: c.account_title,
				new_amount: c.cheque_amount, new_company_bank_account: c.company_bank_account, new_instrument_type: c.instrument_type });
			if (c.status === "Dishonoured") frm.set_value("replacement_reason", "Dishonoured");
		});
	},
	new_cheque_date(frm) {
		if (frm.doc.new_cheque_date && (!frm.doc.new_maturity_date || frm.doc.new_maturity_date < frm.doc.new_cheque_date)) frm.set_value("new_maturity_date", frm.doc.new_cheque_date);
	},
});
