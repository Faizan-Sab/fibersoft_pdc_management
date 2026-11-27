// Fibersoft PDC Management — Dishonoured Cheque
const PDC_API = "fibersoft_pdc_management.pdc.api.";

frappe.ui.form.on("Dishonoured Cheque", {
	setup(frm) {
		frm.set_query("cheque", () => ({ filters: { docstatus: 1, status: ["in", ["Deposited", "Submitted for Clearance", "Realized", "Issued", "Delivered", "Presented"]] } }));
		frm.set_query("bank_account", () => ({ query: PDC_API + "bank_account_query", filters: { company: frm.doc.company } }));
	},
	refresh(frm) {
		if (!frm.is_new()) frm.page.set_indicator(__(frm.doc.recovery_status), fibersoft_pdc.color(frm.doc.recovery_status));
		frm.toggle_reqd("bank_account", flt(frm.doc.bank_charges) > 0);
		frm.toggle_display("charges_recoverable_from_party", frm.doc.transaction_type === "Received");
		if (frm.doc.docstatus === 0 && !frm.is_new() && !frm.doc.approved_by) {
			frm.add_custom_button(__("Approve"), () => frappe.call({ method: PDC_API + "approve", args: { doctype: frm.doc.doctype, name: frm.doc.name }, callback: () => frm.reload_doc() }));
		}
		if (frm.doc.docstatus !== 1) return;
		const open = !["Recovered", "Replaced", "Returned", "Written Off"].includes(frm.doc.recovery_status);
		frappe.db.get_value("Post Dated Cheque", frm.doc.cheque, "status").then((r) => {
			if (r.message?.status !== "Dishonoured") return;
			frm.add_custom_button(__("Create Replacement Cheque"), () => frappe.model.open_mapped_doc({ method: PDC_API + "make_replacement", source_name: frm.doc.cheque }), __("Actions"));
			frm.add_custom_button(__("Return Cheque to Party"), () => frappe.model.open_mapped_doc({ method: PDC_API + "make_return", source_name: frm.doc.cheque }), __("Actions"));
			if (frm.doc.transaction_type === "Received") {
				frm.add_custom_button(__("Re-deposit"), () => frappe.model.open_mapped_doc({ method: PDC_API + "make_deposit", source_name: frm.doc.cheque }), __("Actions"));
			}
		});
		if (open) {
			frm.add_custom_button(__("Add Follow-up"), () => {
				frappe.prompt([
					{ fieldname: "action_taken", fieldtype: "Select", label: __("Action"), options: ["Phone Call", "Visit", "Email", "Letter", "Legal Notice", "Meeting", "Other"], reqd: 1 },
					{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks"), reqd: 1 },
					{ fieldname: "next_follow_up", fieldtype: "Date", label: __("Next Follow-up") },
					{ fieldname: "promised_amount", fieldtype: "Currency", label: __("Promised Amount") },
					{ fieldname: "recovery_status", fieldtype: "Select", label: __("Recovery Status"), default: "Follow-up",
						options: ["Pending", "Follow-up", "Partially Recovered", "Recovered", "Written Off", "Legal Action"] },
				], (v) => {
					const row = frm.add_child("follow_ups");
					Object.assign(row, { follow_up_date: frappe.datetime.get_today(), action_taken: v.action_taken, remarks: v.remarks,
						next_follow_up: v.next_follow_up, promised_amount: v.promised_amount, user: frappe.session.user });
					frm.set_value("recovery_status", v.recovery_status);
					if (v.next_follow_up) frm.set_value("follow_up_date", v.next_follow_up);
					frm.save("Update");
				}, __("Recovery Follow-up"), __("Save"));
			}, __("Actions"));
		}
		frm.add_custom_button(__("Dishonour Notice"), () => frappe.utils.print(frm.doc.doctype, frm.doc.name, "PDC Dishonour Notice", null, frappe.boot.lang), __("View"));
		frm.add_custom_button(__("Cheque"), () => frappe.set_route("Form", "Post Dated Cheque", frm.doc.cheque), __("View"));
	},
	bank_charges(frm) { frm.toggle_reqd("bank_account", flt(frm.doc.bank_charges) > 0); },
	cheque(frm) {
		if (!frm.doc.cheque) return;
		frappe.db.get_value("Post Dated Cheque", frm.doc.cheque, ["cheque_deposit", "company_bank_account", "responsible_user"]).then(async (r) => {
			const c = r.message || {};
			let ba = c.company_bank_account;
			if (c.cheque_deposit) ba = (await frappe.db.get_value("Cheque Deposit", c.cheque_deposit, "bank_account")).message?.bank_account || ba;
			if (ba && !frm.doc.bank_account) frm.set_value("bank_account", ba);
			if (c.responsible_user && !frm.doc.responsible_user) frm.set_value("responsible_user", c.responsible_user);
		});
	},
});
