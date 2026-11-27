// Fibersoft PDC Management — PDC panel on Sales / Purchase Invoice
(() => {
	const handler = {
		refresh(frm) {
			if (frm.doc.docstatus !== 1 || !frappe.model.can_read("Post Dated Cheque")) return;
			const is_sales = frm.doctype === "Sales Invoice";
			if (flt(frm.doc.outstanding_amount) > 0 && frappe.model.can_create("Post Dated Cheque")) {
				frm.add_custom_button(is_sales ? __("Receive Post Dated Cheque") : __("Issue Post Dated Cheque"), () =>
					frappe.model.open_mapped_doc({ method: "fibersoft_pdc_management.pdc.api.make_cheque_from_invoice", frm, args: { doctype: frm.doctype } }),
				__("Create"));
			}
			frappe.call({ method: "fibersoft_pdc_management.pdc.api.get_invoice_cheques", args: { doctype: frm.doctype, name: frm.doc.name } }).then((r) => {
				const rows = r.message || [];
				if (!rows.length) return;
				const html = `<div class="small"><b>${__("Post Dated Cheques")}</b>
					<table class="table table-sm table-bordered mt-1 mb-0"><tr><th>${__("Cheque")}</th><th>${__("Number")}</th><th>${__("Maturity")}</th>
					<th class="text-right">${__("Allocated")}</th><th>${__("Status")}</th></tr>
					${rows.map((c) => `<tr><td><a href="/app/post-dated-cheque/${c.name}">${c.name}</a></td><td>${frappe.utils.escape_html(c.cheque_no)}</td>
						<td>${frappe.datetime.str_to_user(c.maturity_date)}</td><td class="text-right">${format_currency(c.allocated_amount, c.currency)}</td>
						<td>${fibersoft_pdc.pill(c.status)}</td></tr>`).join("")}</table></div>`;
				frm.dashboard.add_section(html, __("Post Dated Cheques"));
			});
		},
	};
	frappe.ui.form.on("Sales Invoice", handler);
	frappe.ui.form.on("Purchase Invoice", handler);
})();
