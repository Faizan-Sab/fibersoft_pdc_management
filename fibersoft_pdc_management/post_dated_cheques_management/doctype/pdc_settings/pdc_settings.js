// Fibersoft PDC Management — Settings
frappe.ui.form.on("PDC Settings", {
	setup(frm) {
		const acc = (root, extra = {}) => () => ({ filters: { company: frm.doc.default_company, is_group: 0, root_type: ["in", root], ...extra } });
		frm.set_query("pdc_received_account", acc(["Asset"]));
		frm.set_query("pdc_issued_account", acc(["Liability"]));
		frm.set_query("pdc_clearing_account", acc(["Asset", "Liability"]));
		frm.set_query("bank_charges_account", acc(["Expense"]));
		frm.set_query("withholding_tax_account", acc(["Asset", "Liability", "Expense"]));
		frm.set_query("dishonoured_cheque_account", acc(["Asset", "Liability"], { account_type: ["in", ["Receivable", "Payable"]] }));
		frm.set_query("default_cost_center", () => ({ filters: { company: frm.doc.default_company, is_group: 0 } }));
		frm.set_query("default_bank_account", () => ({ filters: { company: frm.doc.default_company, is_company_account: 1 } }));
		const row_acc = (root, extra = {}) => (doc, cdt, cdn) => ({ filters: { company: locals[cdt][cdn].company, is_group: 0, root_type: ["in", root], ...extra } });
		frm.set_query("pdc_received_account", "account_mappings", row_acc(["Asset"]));
		frm.set_query("pdc_issued_account", "account_mappings", row_acc(["Liability"]));
		frm.set_query("pdc_clearing_account", "account_mappings", row_acc(["Asset", "Liability"]));
		frm.set_query("bank_charges_account", "account_mappings", row_acc(["Expense"]));
		frm.set_query("withholding_tax_account", "account_mappings", row_acc(["Asset", "Liability", "Expense"]));
		frm.set_query("dishonoured_cheque_account", "account_mappings", row_acc(["Asset", "Liability"], { account_type: ["in", ["Receivable", "Payable"]] }));
		frm.set_query("cost_center", "account_mappings", (doc, cdt, cdn) => ({ filters: { company: locals[cdt][cdn].company, is_group: 0 } }));
	},
	refresh(frm) { frm.trigger("render_guide"); },
	accounting_method(frm) { frm.trigger("render_guide"); },
	render_guide(frm) {
		frappe.call("fibersoft_pdc_management.post_dated_cheques_management.doctype.pdc_settings.pdc_settings.get_method_guide").then((r) => {
			const g = r.message || {};
			const html = Object.keys(g).map((k) => `<div class="pdc-party-card mb-2" style="${k === frm.doc.accounting_method ? "border-color: var(--primary); background: var(--subtle-accent)" : ""}">
				<b>${__(k)}</b>${k === frm.doc.accounting_method ? ` <span class="pdc-pill pdc-green">${__("Selected")}</span>` : ""}
				<div class="small mt-1">${__(g[k])}</div></div>`).join("");
			frm.get_field("accounting_method_help").$wrapper.html(html +
				`<div class="small text-muted">${__("The method is stored on each cheque when it is submitted, so changing it later only affects new cheques. Security Cheques never post accounting until encashed.")}</div>`);
		});
	},
});
