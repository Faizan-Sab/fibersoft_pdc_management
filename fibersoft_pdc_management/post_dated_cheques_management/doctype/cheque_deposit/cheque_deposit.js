// Fibersoft PDC Management — Cheque Deposit
const PDC_API = "fibersoft_pdc_management.pdc.api.";

frappe.ui.form.on("Cheque Deposit", {
	setup(frm) {
		frm.set_query("bank_account", () => ({ query: PDC_API + "bank_account_query", filters: { company: frm.doc.company } }));
		frm.set_query("cheque", "cheques", () => ({
			filters: { company: frm.doc.company, transaction_type: "Received", docstatus: 1, status: ["in", ["Received", "In Custody", "Dishonoured"]] },
		}));
	},
	refresh(frm) {
		if (!frm.is_new()) frm.page.set_indicator(__(frm.doc.status), fibersoft_pdc.color(frm.doc.status));
		frm.fields_dict.get_cheques.$input?.addClass("btn-primary");
		frm.toggle_display("get_cheques", frm.doc.docstatus === 0);
		if (frm.doc.docstatus === 0 && !frm.is_new() && !frm.doc.approved_by) {
			frm.add_custom_button(__("Approve"), () => frappe.call({ method: PDC_API + "approve", args: { doctype: frm.doc.doctype, name: frm.doc.name }, callback: () => frm.reload_doc() }));
		}
		if (frm.doc.docstatus === 1) {
			if (flt(frm.doc.pending_count) > 0) {
				frm.add_custom_button(__("Submit for Clearance"), () => frm.call("submit_for_clearance").then((r) => {
					frappe.show_alert({ message: __("{0} cheque(s) submitted for clearance", [r.message || 0]), indicator: "green" });
					frm.reload_doc();
				}), __("Actions"));
				frm.add_custom_button(__("Record Clearance"), () => fibersoft_pdc.open_mapped("make_clearance_from_deposit", frm), __("Actions"));
				frm.add_custom_button(__("Record Dishonour"), () => {
					const pending = frm.doc.cheques.filter((r) => ["Deposited", "Submitted for Clearance", "Realized"].includes(r.clearance_status));
					frappe.prompt({ fieldname: "cheque", fieldtype: "Select", label: __("Cheque"), reqd: 1,
						options: pending.map((r) => ({ label: `${r.cheque_no} · ${r.party_name || ""} · ${format_currency(r.amount, r.currency)}`, value: r.cheque })) },
					(v) => frappe.model.open_mapped_doc({ method: PDC_API + "make_dishonour", source_name: v.cheque }), __("Record Dishonour"));
				}, __("Actions"));
			}
			frm.add_custom_button(__("Deposit Slip"), () => frappe.utils.print(frm.doc.doctype, frm.doc.name, "PDC Deposit Slip", null, frappe.boot.lang), __("View"));
		}
	},
	bank_account(frm) {
		if (frm.doc.bank_account) frappe.db.get_value("Bank Account", frm.doc.bank_account, "branch_code").then((r) => r.message?.branch_code && !frm.doc.bank_branch && frm.set_value("bank_branch", r.message.branch_code));
	},
	get_cheques(frm) {
		if (!frm.doc.company) return frappe.msgprint(__("Select the company first"));
		new frappe.ui.form.MultiSelectDialog({
			doctype: "Post Dated Cheque",
			target: frm,
			setters: { party: null, maturity_date: null, bank: null },
			add_filters_group: 1,
			date_field: "maturity_date",
			columns: ["party_name", "cheque_no", "cheque_amount", "maturity_date", "status"],
			get_query() {
				return { filters: { company: frm.doc.company, transaction_type: "Received", docstatus: 1,
					status: ["in", ["Received", "In Custody", "Dishonoured"]], name: ["not in", (frm.doc.cheques || []).map((r) => r.cheque)] } };
			},
			action(selections) {
				if (!selections.length) return;
				frappe.call({ method: PDC_API + "get_depositable_cheques", args: { company: frm.doc.company }, callback(r) {
					const by = {};
					(r.message || []).forEach((c) => (by[c.name] = c));
					selections.forEach((name) => {
						const c = by[name];
						if (!c) return;
						const row = frm.add_child("cheques");
						Object.assign(row, { cheque: c.name, party_type: c.party_type, party: c.party, party_name: c.party_name, cheque_no: c.cheque_no,
							bank: c.bank, cheque_date: c.cheque_date, maturity_date: c.maturity_date, currency: c.currency, amount: c.cheque_amount,
							base_amount: c.base_cheque_amount, clearance_status: c.status });
					});
					frm.refresh_field("cheques");
					frm.trigger("calculate");
					cur_dialog && cur_dialog.hide();
				} });
			},
		});
	},
	calculate(frm) {
		let total = 0;
		(frm.doc.cheques || []).forEach((r) => (total += flt(r.base_amount)));
		frm.set_value("total_cheques", (frm.doc.cheques || []).length);
		frm.set_value("total_amount", total);
	},
});

frappe.ui.form.on("Cheque Deposit Item", {
	cheque(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.cheque) return;
		frappe.db.get_value("Post Dated Cheque", row.cheque, ["party_type", "party", "party_name", "cheque_no", "bank", "cheque_date", "maturity_date",
			"currency", "cheque_amount", "base_cheque_amount", "status"]).then((r) => {
			const c = r.message || {};
			frappe.model.set_value(cdt, cdn, { party_type: c.party_type, party: c.party, party_name: c.party_name, cheque_no: c.cheque_no, bank: c.bank,
				cheque_date: c.cheque_date, maturity_date: c.maturity_date, currency: c.currency, amount: c.cheque_amount, base_amount: c.base_cheque_amount,
				clearance_status: c.status });
			frm.trigger("calculate");
		});
	},
	cheques_remove(frm) { frm.trigger("calculate"); },
});
