// Fibersoft PDC Management — Post Dated Cheque
const PDC_API = "fibersoft_pdc_management.pdc.api.";

frappe.ui.form.on("Post Dated Cheque", {
	setup(frm) {
		frm.set_query("party_account", () => ({
			filters: { company: frm.doc.company, is_group: 0, ...(frm.doc.party_type === "Other" ? { account_type: ["not in", ["Receivable", "Payable"]] } : {}) },
		}));
		frm.set_query("company_bank_account", () => ({
			query: PDC_API + "bank_account_query", filters: { company: frm.doc.company },
		}));
		frm.set_query("reference_doctype", "allocations", () => ({
			filters: { name: ["in", frm.doc.party_type === "Supplier" ? ["Purchase Invoice"] : ["Sales Invoice"]] },
		}));
		frm.set_query("reference_name", "allocations", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			const f = { docstatus: 1, company: frm.doc.company, outstanding_amount: [">", 0], currency: frm.doc.currency };
			f[row.reference_doctype === "Purchase Invoice" ? "supplier" : "customer"] = frm.doc.party;
			return { filters: f };
		});
		frm.set_query("bank", () => ({}));
	},

	onload(frm) {
		if (frm.is_new()) {
			const params = frappe.utils.get_query_params();
			if (params.transaction_type && !frm.doc.__pdc_type_set) {
				frm.set_value("transaction_type", params.transaction_type);
				frm.doc.__pdc_type_set = 1;
			}
			if (!frm.doc.currency && frm.doc.company) {
				frm.set_value("currency", frappe.get_doc(":Company", frm.doc.company)?.default_currency);
			}
		}
	},

	refresh(frm) {
		frm.trigger("toggle_fields");
		frm.trigger("set_indicator");
		frm.trigger("render_party_summary");
		frm.trigger("render_timeline");
		frm.trigger("add_actions");
		if (frm.doc.docstatus === 0 && frm.doc.maturity_date) {
			const days = frappe.datetime.get_day_diff(frm.doc.maturity_date, frappe.datetime.get_today());
			frm.set_value("days_to_maturity", days);
		}
		frm.fields_dict.get_outstanding_invoices.$input?.addClass("btn-primary");
	},

	set_indicator(frm) {
		if (frm.is_new()) return;
		let label = __(frm.doc.status);
		if (["Received", "In Custody", "Issued", "Delivered"].includes(frm.doc.status) && frm.doc.maturity_date) {
			const d = frappe.datetime.get_day_diff(frm.doc.maturity_date, frappe.datetime.get_today());
			label += d < 0 ? " · " + __("overdue {0}d", [-d]) : d === 0 ? " · " + __("matures today") : " · " + __("{0}d to maturity", [d]);
		}
		frm.page.set_indicator(label, fibersoft_pdc.color(frm.doc.status));
	},

	toggle_fields(frm) {
		const d = frm.doc;
		const other = d.party_type === "Other";
		const invoiceable = ["Customer", "Supplier"].includes(d.party_type) && d.purpose !== "Security Cheque";
		frm.toggle_display("party", !other);
		frm.set_df_property("party_name", "read_only", other ? 0 : 1);
		frm.toggle_reqd("party_name", other);
		frm.toggle_display("allocation_section", invoiceable);
		frm.toggle_display(["sales_order", "delivery_note"], d.transaction_type === "Received");
		frm.toggle_display(["purchase_order", "purchase_receipt"], d.transaction_type === "Issued");
		frm.toggle_reqd("company_bank_account", d.transaction_type === "Issued");
		frm.set_df_property("company_bank_account", "label", d.transaction_type === "Issued" ? __("Issuing Bank Account") : __("Intended Deposit Bank Account"));
		frm.set_df_property("bank", "label", d.transaction_type === "Issued" ? __("Bank Name (Our Bank)") : __("Bank Name (Drawer Bank)"));
		frm.toggle_display(["delivered_to", "delivery_date", "recipient_acknowledged", "acknowledgement_attachment", "issued_by"], d.transaction_type === "Issued");
		frm.toggle_display(["received_by", "received_on", "handed_over_to", "handover_date"], d.transaction_type === "Received");
		frm.toggle_display("exchange_rate", d.currency && d.company && d.currency !== (frappe.get_doc(":Company", d.company) || {}).default_currency);
		frm.toggle_display("cancellation_remarks", d.docstatus > 0);
		const opts = d.transaction_type === "Issued"
			? ["Against Invoices", "Advance", "Security Deposit", "Security Cheque", "Expense Payment", "Other"]
			: ["Against Invoices", "Advance", "Security Deposit", "Security Cheque", "Other"];
		frm.set_df_property("purpose", "options", opts);
	},

	transaction_type(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.set_value("party_type", frm.doc.transaction_type === "Issued" ? "Supplier" : "Customer");
		frm.set_value("party", null);
		frm.clear_table("allocations");
		frm.refresh_field("allocations");
		frm.trigger("toggle_fields");
	},
	party_type(frm) {
		frm.set_value("party", null);
		frm.set_value("party_account", null);
		if (frm.doc.party_type === "Other") frm.set_value("party_name", "");
		frm.clear_table("allocations");
		frm.refresh_field("allocations");
		frm.trigger("toggle_fields");
	},
	purpose(frm) { frm.trigger("toggle_fields"); },

	party(frm) {
		if (!frm.doc.party || frm.doc.party_type === "Other") return;
		frappe.call({
			method: PDC_API + "get_party_details",
			args: { party_type: frm.doc.party_type, party: frm.doc.party, company: frm.doc.company },
			callback(r) {
				if (!r.message) return;
				frm.set_value("party_name", r.message.party_name);
				frm.set_value("party_account", r.message.party_account);
				if (r.message.currency && frm.doc.docstatus === 0) frm.set_value("currency", r.message.currency);
			},
		});
		frm.trigger("render_party_summary");
	},

	company(frm) {
		const ccy = (frappe.get_doc(":Company", frm.doc.company) || {}).default_currency;
		if (ccy) frm.set_value("currency", ccy);
		if (frm.doc.party) frm.trigger("party");
	},

	currency(frm) {
		const ccy = (frappe.get_doc(":Company", frm.doc.company) || {}).default_currency;
		if (!frm.doc.currency || frm.doc.currency === ccy) {
			frm.set_value("exchange_rate", 1);
		} else {
			frappe.call({
				method: "erpnext.setup.utils.get_exchange_rate",
				args: { from_currency: frm.doc.currency, to_currency: ccy, transaction_date: frm.doc.posting_date },
				callback: (r) => r.message && frm.set_value("exchange_rate", r.message),
			});
		}
		frm.trigger("toggle_fields");
		frm.trigger("calculate");
	},

	cheque_date(frm) {
		if (frm.doc.cheque_date && (!frm.doc.maturity_date || frm.doc.maturity_date < frm.doc.cheque_date)) {
			frm.set_value("maturity_date", frm.doc.cheque_date);
		}
	},
	maturity_date(frm) {
		if (frm.doc.maturity_date) frm.set_value("days_to_maturity", frappe.datetime.get_day_diff(frm.doc.maturity_date, frappe.datetime.get_today()));
	},
	cheque_no(frm) { frm.trigger("check_duplicate"); },
	bank(frm) { frm.trigger("check_duplicate"); },
	bank_account_no(frm) { frm.trigger("check_duplicate"); },
	company_bank_account(frm) { frm.trigger("check_duplicate"); },

	check_duplicate(frm) {
		if (!frm.doc.cheque_no || !frm.doc.company) return;
		frappe.call({
			method: PDC_API + "check_duplicate",
			args: {
				company: frm.doc.company, transaction_type: frm.doc.transaction_type, cheque_no: frm.doc.cheque_no,
				bank: frm.doc.bank, bank_account_no: frm.doc.bank_account_no, company_bank_account: frm.doc.company_bank_account,
				name: frm.is_new() ? null : frm.doc.name,
			},
			callback(r) {
				const m = r.message || {};
				if (m.exact && m.exact.length) {
					const links = m.exact.map((x) => `<a href="/app/post-dated-cheque/${x.name}">${x.name}</a> (${__(x.status)}, ${x.party_name || ""})`).join("<br>");
					frappe.msgprint({ title: __("Duplicate Cheque"), indicator: "red",
						message: __("Cheque number {0} already exists for this bank and company:", [frm.doc.cheque_no]) + "<br>" + links });
				} else if (m.similar && m.similar.length) {
					frappe.show_alert({ message: __("Cheque number {0} exists with a different bank ({1} record(s)). Please verify.", [frm.doc.cheque_no, m.similar.length]), indicator: "orange" }, 7);
				}
			},
		});
	},

	cheque_amount(frm) { frm.trigger("calculate"); },
	exchange_rate(frm) { frm.trigger("calculate"); },

	calculate(frm) {
		const d = frm.doc;
		let allocated = 0;
		(d.allocations || []).forEach((r) => (allocated += flt(r.allocated_amount)));
		frm.set_value("allocated_amount", flt(allocated, 2));
		frm.set_value("unallocated_amount", flt(flt(d.cheque_amount) - allocated, 2));
		frm.set_value("base_cheque_amount", flt(flt(d.cheque_amount) * flt(d.exchange_rate || 1), 2));
	},

	get_outstanding_invoices(frm) {
		if (!frm.doc.party || !frm.doc.company) {
			frappe.msgprint(__("Please select the company and party first"));
			return;
		}
		frappe.call({
			method: PDC_API + "get_outstanding_invoices",
			args: { party_type: frm.doc.party_type, party: frm.doc.party, company: frm.doc.company, currency: frm.doc.currency, cheque: frm.is_new() ? null : frm.doc.name },
			freeze: true,
			callback(r) {
				const rows = r.message || [];
				if (!rows.length) {
					frappe.msgprint(__("No outstanding invoices available for allocation"));
					return;
				}
				const d = new frappe.ui.Dialog({
					title: __("Select Invoices to Allocate"),
					size: "large",
					fields: [
						{ fieldtype: "HTML", fieldname: "info" },
						{ fieldtype: "Table", fieldname: "invoices", cannot_add_rows: true, in_place_edit: true, data: rows.map((x) => ({ ...x, select: 1 })),
							fields: [
								{ fieldtype: "Check", fieldname: "select", label: __("Select"), in_list_view: 1, columns: 1 },
								{ fieldtype: "Data", fieldname: "reference_name", label: __("Invoice"), in_list_view: 1, read_only: 1, columns: 2 },
								{ fieldtype: "Date", fieldname: "due_date", label: __("Due Date"), in_list_view: 1, read_only: 1, columns: 2 },
								{ fieldtype: "Currency", fieldname: "invoice_amount", label: __("Invoice Amount"), in_list_view: 1, read_only: 1, columns: 2 },
								{ fieldtype: "Currency", fieldname: "outstanding_amount", label: __("Available Outstanding"), in_list_view: 1, read_only: 1, columns: 2 },
							] },
					],
					primary_action_label: __("Allocate (oldest first)"),
					primary_action(values) {
						const chosen = (values.invoices || []).filter((x) => x.select);
						let remaining = flt(frm.doc.cheque_amount);
						frm.clear_table("allocations");
						chosen.forEach((x) => {
							if (remaining <= 0) return;
							const amt = Math.min(remaining, flt(x.outstanding_amount));
							const row = frm.add_child("allocations");
							Object.assign(row, { reference_doctype: x.reference_doctype, reference_name: x.reference_name, posting_date: x.posting_date,
								due_date: x.due_date, invoice_amount: x.invoice_amount, outstanding_amount: x.outstanding_amount, allocated_amount: amt,
								account: x.account, currency: x.currency });
							remaining -= amt;
						});
						frm.refresh_field("allocations");
						frm.trigger("calculate");
						d.hide();
					},
				});
				d.fields_dict.info.$wrapper.html(`<p class="text-muted small">${__("Cheque amount {0} will be allocated to the selected invoices, oldest due first. Remaining amount stays unallocated (advance).", [fibersoft_pdc.money(frm.doc.cheque_amount, frm.doc.currency)])}</p>`);
				d.show();
			},
		});
	},

	render_party_summary(frm) {
		const wrapper = frm.get_field("party_summary_html").$wrapper;
		wrapper.empty();
		if (!frm.doc.party || frm.doc.party_type === "Other") return;
		frappe.call({
			method: PDC_API + "get_party_summary",
			args: { party_type: frm.doc.party_type, party: frm.doc.party, company: frm.doc.company },
			callback(r) {
				const s = r.message;
				if (!s || !s.total_count && !s.invoice_outstanding) {
					wrapper.html(`<div class="pdc-party-card text-muted small">${__("No previous cheques for this party.")}</div>`);
					return;
				}
				const ccy = (frappe.get_doc(":Company", frm.doc.company) || {}).default_currency;
				const m = (v) => fibersoft_pdc.money(v, ccy);
				const item = (label, value, cls = "") => `<div class="pdc-ps-item"><div class="pdc-ps-label">${label}</div><div class="pdc-ps-value ${cls}">${value}</div></div>`;
				const flags = (s.risk_flags || []).map((f) => `<span class="pdc-flag ${f.level}">⚠ ${frappe.utils.escape_html(f.label)}</span>`).join("");
				const list_route = `/app/post-dated-cheque?party=${encodeURIComponent(frm.doc.party)}`;
				wrapper.html(`<div class="pdc-party-card">
					<div class="d-flex justify-content-between mb-2"><b>${__("Cheque History")}: ${frappe.utils.escape_html(frm.doc.party_name || frm.doc.party)}</b>
						<a href="${list_route}" class="small">${__("View all")} →</a></div>
					<div class="pdc-ps-grid">
						${item(__("Total PDCs"), `${s.total_count} · ${m(s.total_amount)}`)}
						${item(__("Open PDCs"), `${s.open_count} · ${m(s.open_amount)}`)}
						${item(__("Realized"), m(s.realized_amount), "pdc-text-green")}
						${item(__("Dishonoured"), `${s.dishonoured_count} · ${m(s.dishonoured_amount)}`, s.dishonoured_count ? "pdc-text-red" : "")}
						${item(__("Overdue"), `${s.overdue_count} · ${m(s.overdue_amount)}`, s.overdue_count ? "pdc-text-orange" : "")}
						${s.invoice_outstanding !== undefined ? item(__("Invoice Outstanding"), m(s.invoice_outstanding)) : ""}
						${s.invoice_outstanding ? item(__("PDC Coverage"), `${s.coverage_percent}%`) : ""}
					</div>${flags}</div>`);
			},
		});
	},

	render_timeline(frm) {
		const wrapper = frm.get_field("timeline_html").$wrapper;
		wrapper.empty();
		if (frm.is_new()) return;
		frappe.call({
			method: PDC_API + "get_cheque_timeline",
			args: { cheque: frm.doc.name },
			callback(r) {
				const t = r.message || {};
				let html = "";
				if ((t.chain || []).length) {
					html += `<div class="pdc-chain"><b>${__("Replacement chain")}:</b> ` + t.chain.map((c) =>
						`<a href="/app/post-dated-cheque/${c.name}" class="${c.name === frm.doc.name ? "bold" : ""}">${frappe.utils.escape_html(c.cheque_no)}</a> ${fibersoft_pdc.pill(c.status)}`).join(" → ") + "</div>";
				}
				html += '<div class="pdc-timeline">';
				(t.events || []).forEach((e) => {
					const ref = e.reference_name ? ` · <a href="/app/${frappe.router.slug(e.reference_doctype)}/${e.reference_name}">${e.reference_name}</a>` : "";
					const je = e.journal_entry ? ` · <a href="/app/journal-entry/${e.journal_entry}">${e.journal_entry}</a>` : "";
					html += `<div class="pdc-tl-item"><span class="pdc-tl-dot ${e.color}"></span>
						<div class="pdc-tl-head">${__(e.event)} ${e.to_status ? fibersoft_pdc.pill(e.to_status) : ""}</div>
						<div class="pdc-tl-meta">${frappe.datetime.str_to_user(e.event_time)} · ${frappe.utils.escape_html(e.user_name || e.user)}${ref}${je}</div>
						${e.remarks ? `<div class="pdc-tl-remarks">${frappe.utils.escape_html(e.remarks)}</div>` : ""}</div>`;
				});
				html += "</div>";
				const entries = (t.entries || []);
				if (entries.length) {
					html += `<div class="mt-3"><b>${__("Accounting Entries")}</b><table class="table table-sm table-bordered mt-1 small"><tr><th>${__("Entry")}</th><th>${__("Event")}</th><th>${__("Date")}</th><th class="text-right">${__("Amount")}</th><th>${__("State")}</th></tr>` +
						entries.map((j) => `<tr><td><a href="/app/journal-entry/${j.name}">${j.name}</a></td><td>${__(j.pdc_event)}</td><td>${frappe.datetime.str_to_user(j.posting_date)}</td>
							<td class="text-right">${format_currency(j.total_debit, (frappe.get_doc(":Company", frm.doc.company) || {}).default_currency)}</td><td>${j.docstatus === 2 ? `<span class="pdc-pill pdc-grey">${__("Cancelled")}</span>` : j.pdc_reversed ? `<span class="pdc-pill pdc-orange">${__("Reversed")}</span>` : `<span class="pdc-pill pdc-green">${__("Active")}</span>`}</td></tr>`).join("") + "</table></div>";
				}
				wrapper.html(html || `<p class="text-muted">${__("No events yet")}</p>`);
			},
		});
	},

	add_actions(frm) {
		const d = frm.doc;
		const can = (a) => (frm.doc.__onload?.allowed_actions || []).includes(a);
		const grp = __("Actions");
		if (d.docstatus === 0 && !frm.is_new() && d.status !== "Approved" && can("Approve")) {
			frm.add_custom_button(__("Approve"), () => frappe.call({ method: PDC_API + "approve", args: { doctype: d.doctype, name: d.name }, callback: () => frm.reload_doc() }));
		}
		if (d.docstatus !== 1) return;
		const st = d.status;
		const mapped = (m) => () => fibersoft_pdc.open_mapped(m, frm);
		if (d.transaction_type === "Received") {
			if (["Received", "In Custody"].includes(st) && can("Custody Transfer")) frm.add_custom_button(__("Transfer Custody"), () => frm.trigger("custody_dialog"), grp);
			if (["Received", "In Custody", "Dishonoured"].includes(st) && can("Deposit")) {
				frm.add_custom_button(st === "Dishonoured" ? __("Re-deposit") : __("Create Deposit"), mapped("make_deposit"), grp);
			}
			if (["Deposited", "Submitted for Clearance"].includes(st) && can("Clear")) {
				frm.add_custom_button(__("Record Clearance"), mapped("make_clearance"), grp);
			}
			if (["Deposited", "Submitted for Clearance", "Realized"].includes(st) && can("Dishonour")) frm.add_custom_button(__("Record Dishonour"), mapped("make_dishonour"), grp);
		} else {
			if (["Issued", "Delivered"].includes(st) && can("Delivery")) frm.add_custom_button(__("Mark Delivered"), () => frm.trigger("delivery_dialog"), grp);
			if (["Issued", "Delivered"].includes(st) && can("Clear")) frm.add_custom_button(__("Mark Presented"), () => frm.trigger("presented_dialog"), grp);
			if (["Issued", "Delivered", "Presented"].includes(st) && can("Clear")) frm.add_custom_button(__("Record Clearance"), mapped("make_clearance"), grp);
			if (["Issued", "Delivered", "Presented"].includes(st) && can("Dishonour")) frm.add_custom_button(__("Record Dishonour"), mapped("make_dishonour"), grp);
		}
		const returnable = d.transaction_type === "Received" ? ["Received", "In Custody", "Dishonoured", "Expired"] : ["Issued", "Delivered", "Dishonoured", "Expired"];
		if (returnable.includes(st) && can("Return")) frm.add_custom_button(__("Return Cheque"), mapped("make_return"), grp);
		if (returnable.includes(st) && can("Replace")) frm.add_custom_button(__("Replace Cheque"), mapped("make_replacement"), grp);
		if (["Received", "In Custody", "Issued", "Delivered", "Expired"].includes(st) && can("Cancel")) frm.add_custom_button(__("Cancel Cheque"), () => frm.trigger("cancel_dialog"), grp);

		frm.add_custom_button(__("Accounting Entries"), () => frappe.set_route("List", "Journal Entry", { pdc_cheque: d.name }), __("View"));
		frm.add_custom_button(__("Event History"), () => frappe.set_route("List", "PDC Event", { cheque: d.name }), __("View"));
		if (d.party) frm.add_custom_button(__("Party Cheques"), () => frappe.set_route("List", "Post Dated Cheque", { party: d.party }), __("View"));
		frm.add_custom_button(d.transaction_type === "Received" ? __("Receipt Voucher") : __("Issuance Voucher"), () => {
			const fmt = d.transaction_type === "Received" ? "PDC Receipt Voucher" : "PDC Issuance Voucher";
			frappe.utils.print(d.doctype, d.name, fmt, null, frappe.boot.lang);
		}, __("View"));
	},

	custody_dialog(frm) {
		const dlg = new frappe.ui.Dialog({
			title: __("Transfer Custody"),
			fields: [
				{ fieldname: "handed_over_to", fieldtype: "Data", label: __("Handed Over To"), reqd: 1 },
				{ fieldname: "custodian", fieldtype: "Link", options: "User", label: __("New Custodian (User)") },
				{ fieldname: "location", fieldtype: "Select", label: __("Location"), options: ["Office", "Cash Department", "Finance Department", "Bank", "Other"], default: frm.doc.current_location },
				{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
			],
			primary_action_label: __("Transfer"),
			primary_action(v) {
				frappe.call({ method: PDC_API + "transfer_custody", args: { cheque: frm.doc.name, ...v }, freeze: true,
					callback() { dlg.hide(); frm.reload_doc(); } });
			},
		});
		dlg.show();
	},

	delivery_dialog(frm) {
		const dlg = new frappe.ui.Dialog({
			title: __("Record Cheque Delivery"),
			fields: [
				{ fieldname: "delivered_to", fieldtype: "Data", label: __("Delivered To (Recipient)"), reqd: 1 },
				{ fieldname: "delivery_date", fieldtype: "Date", label: __("Delivery Date"), default: frappe.datetime.get_today(), reqd: 1 },
				{ fieldname: "acknowledged", fieldtype: "Check", label: __("Recipient Acknowledgement Received") },
				{ fieldname: "attachment", fieldtype: "Attach", label: __("Acknowledgement") },
				{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
			],
			primary_action_label: __("Save"),
			primary_action(v) {
				frappe.call({ method: PDC_API + "mark_delivered", args: { cheque: frm.doc.name, ...v }, freeze: true,
					callback() { dlg.hide(); frm.reload_doc(); } });
			},
		});
		dlg.show();
	},

	presented_dialog(frm) {
		frappe.prompt([
			{ fieldname: "presented_on", fieldtype: "Date", label: __("Presented On"), default: frappe.datetime.get_today(), reqd: 1 },
			{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
		], (v) => frappe.call({ method: PDC_API + "mark_presented", args: { cheque: frm.doc.name, ...v }, freeze: true, callback: () => frm.reload_doc() }),
		__("Mark Cheque Presented"), __("Save"));
	},

	cancel_dialog(frm) {
		frappe.prompt([{ fieldname: "remarks", fieldtype: "Small Text", label: __("Cancellation Remarks"), reqd: 1 }], (v) => {
			frappe.confirm(__("Cancel cheque {0}? Its accounting entries will be cancelled.", [frm.doc.cheque_no]), () =>
				frappe.call({ method: PDC_API + "cancel_cheque", args: { cheque: frm.doc.name, remarks: v.remarks }, freeze: true, callback: () => frm.reload_doc() }));
		}, __("Cancel Cheque"), __("Continue"));
	},
});

frappe.ui.form.on("PDC Invoice Allocation", {
	allocated_amount(frm) { frm.trigger("calculate"); },
	allocations_remove(frm) { frm.trigger("calculate"); },
	reference_name(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.reference_name) return;
		frappe.db.get_value(row.reference_doctype, row.reference_name, ["posting_date", "due_date", "grand_total", "outstanding_amount"]).then((r) => {
			const v = r.message || {};
			frappe.model.set_value(cdt, cdn, { posting_date: v.posting_date, due_date: v.due_date, invoice_amount: v.grand_total, outstanding_amount: v.outstanding_amount });
			if (!row.allocated_amount) {
				const rem = flt(frm.doc.cheque_amount) - flt(frm.doc.allocated_amount);
				frappe.model.set_value(cdt, cdn, "allocated_amount", Math.max(0, Math.min(rem, flt(v.outstanding_amount))));
			}
		});
	},
	allocations_add(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "reference_doctype", frm.doc.party_type === "Supplier" ? "Purchase Invoice" : "Sales Invoice");
	},
});
