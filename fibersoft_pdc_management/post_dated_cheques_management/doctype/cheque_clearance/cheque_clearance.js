// Fibersoft PDC Management — Cheque Clearance
const PDC_API = "fibersoft_pdc_management.pdc.api.";

frappe.ui.form.on("Cheque Clearance", {
	setup(frm) {
		frm.set_query("bank_account", () => ({ query: PDC_API + "bank_account_query", filters: { company: frm.doc.company } }));
		frm.set_query("cheque_deposit", () => ({ filters: { company: frm.doc.company, docstatus: 1, pending_count: [">", 0] } }));
		frm.set_query("cheque", "items", () => ({
			filters: { company: frm.doc.company, transaction_type: frm.doc.transaction_type, docstatus: 1,
				status: ["in", frm.doc.transaction_type === "Issued" ? ["Issued", "Delivered", "Presented"] : ["Deposited", "Submitted for Clearance"]],
				...(frm.doc.cheque_deposit ? { cheque_deposit: frm.doc.cheque_deposit } : {}) },
		}));
	},
	refresh(frm) {
		frm.fields_dict.get_cheques.$input?.addClass("btn-primary");
		frm.toggle_display("get_cheques", frm.doc.docstatus === 0);
		frm.toggle_display("cheque_deposit", frm.doc.transaction_type === "Received");
		frm.toggle_display("total_withholding_tax", frm.doc.transaction_type === "Received");
		if (frm.doc.docstatus === 0 && !frm.is_new() && !frm.doc.approved_by) {
			frm.add_custom_button(__("Approve"), () => frappe.call({ method: PDC_API + "approve", args: { doctype: frm.doc.doctype, name: frm.doc.name }, callback: () => frm.reload_doc() }));
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Accounting Entries"), () => frappe.set_route("List", "Journal Entry", { pdc_reference_name: frm.doc.name }), __("View"));
		}
	},
	transaction_type(frm) { frm.clear_table("items"); frm.refresh_fields(); frm.trigger("refresh"); },
	cheque_deposit(frm) {
		if (!frm.doc.cheque_deposit) return;
		frappe.db.get_value("Cheque Deposit", frm.doc.cheque_deposit, "bank_account").then((r) => {
			if (r.message?.bank_account) frm.set_value("bank_account", r.message.bank_account);
			frm.trigger("get_cheques");
		});
	},
	get_cheques(frm) {
		if (!frm.doc.company) return frappe.msgprint(__("Select the company first"));
		frappe.call({
			method: PDC_API + "get_clearable_cheques",
			args: { company: frm.doc.company, transaction_type: frm.doc.transaction_type, cheque_deposit: frm.doc.cheque_deposit, bank_account: frm.doc.bank_account },
			freeze: true,
			callback(r) {
				const rows = r.message || [];
				if (!rows.length) return frappe.msgprint(__("No cheques awaiting clearance"));
				frm.clear_table("items");
				rows.forEach((x) => Object.assign(frm.add_child("items"), x));
				frm.refresh_field("items");
				frm.trigger("calculate");
			},
		});
	},
	calculate(frm) {
		const t = { amount: 0, realized: 0, charges: 0, wht: 0 };
		(frm.doc.items || []).forEach((r) => {
			const rate = flt(r.exchange_rate) || 1;
			t.amount += flt(r.cheque_amount) * rate; t.realized += flt(r.realized_amount) * rate;
			t.charges += flt(r.bank_charges) * rate; t.wht += flt(r.withholding_tax) * rate;
		});
		frm.set_value({ total_cheque_amount: t.amount, total_realized_amount: t.realized, total_bank_charges: t.charges, total_withholding_tax: t.wht });
	},
});

const recalc_realized = (frm, cdt, cdn) => {
	const r = locals[cdt][cdn];
	if (frm.doc.transaction_type === "Received") {
		frappe.model.set_value(cdt, cdn, "realized_amount", flt(r.cheque_amount) - flt(r.bank_charges) - flt(r.withholding_tax));
	}
	frm.trigger("calculate");
};

frappe.ui.form.on("Cheque Clearance Item", {
	cheque(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.cheque) return;
		frappe.db.get_value("Post Dated Cheque", row.cheque, ["party_type", "party", "party_name", "cheque_no", "currency", "cheque_amount", "exchange_rate"]).then((r) => {
			const c = r.message || {};
			frappe.model.set_value(cdt, cdn, { party_type: c.party_type, party: c.party, party_name: c.party_name, cheque_no: c.cheque_no,
				currency: c.currency, cheque_amount: c.cheque_amount, exchange_rate: c.exchange_rate, realized_amount: c.cheque_amount });
			frm.trigger("calculate");
		});
	},
	bank_charges: recalc_realized,
	withholding_tax: recalc_realized,
	realized_amount(frm) { frm.trigger("calculate"); },
	exchange_rate(frm) { frm.trigger("calculate"); },
	items_remove(frm) { frm.trigger("calculate"); },
});
