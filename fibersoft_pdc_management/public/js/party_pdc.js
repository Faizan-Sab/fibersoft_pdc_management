// Fibersoft PDC Management — PDC summary on Customer / Supplier
(() => {
	const handler = {
		refresh(frm) {
			if (frm.is_new() || !frappe.model.can_read("Post Dated Cheque")) return;
			const is_cust = frm.doctype === "Customer";
			if (frappe.model.can_create("Post Dated Cheque")) {
				frm.add_custom_button(is_cust ? __("Receive Post Dated Cheque") : __("Issue Post Dated Cheque"), () =>
					frappe.new_doc("Post Dated Cheque", { transaction_type: is_cust ? "Received" : "Issued", party_type: frm.doctype, party: frm.doc.name }),
				__("Create"));
			}
			frappe.call({ method: "fibersoft_pdc_management.pdc.api.get_party_summary", args: { party_type: frm.doctype, party: frm.doc.name } }).then((r) => {
				const s = r.message;
				if (!s || !s.total_count) return;
				frm.dashboard.add_indicator(__("Open PDCs: {0}", [format_currency(s.open_amount)]), "blue");
				if (s.overdue_count) frm.dashboard.add_indicator(__("Overdue PDCs: {0}", [s.overdue_count]), "orange");
				if (s.dishonoured_count) frm.dashboard.add_indicator(__("Dishonoured: {0}", [s.dishonoured_count]), "red");
			});
		},
	};
	frappe.ui.form.on("Customer", handler);
	frappe.ui.form.on("Supplier", handler);
})();
