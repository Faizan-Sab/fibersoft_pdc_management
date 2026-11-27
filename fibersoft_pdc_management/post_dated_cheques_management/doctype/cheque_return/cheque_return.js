// Fibersoft PDC Management — Cheque Return
frappe.ui.form.on("Cheque Return", {
	setup(frm) {
		frm.set_query("cheque", () => ({ filters: { docstatus: 1, status: ["in", ["Received", "In Custody", "Issued", "Delivered", "Dishonoured", "Expired"]] } }));
	},
	refresh(frm) {
		frm.set_df_property("counterparty_person", "label", frm.doc.transaction_type === "Issued" ? __("Returned By (Recipient)") : __("Returned To (Person)"));
		if (frm.doc.docstatus === 1) frm.add_custom_button(__("Cheque"), () => frappe.set_route("Form", "Post Dated Cheque", frm.doc.cheque), __("View"));
	},
	cheque(frm) { frm.trigger("refresh"); },
});
