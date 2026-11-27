// Fibersoft PDC Management — PDC Dashboard
frappe.pages["pdc-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("PDC Dashboard"), single_column: true });
	wrapper.pdc_dashboard = new PDCDashboard(page, wrapper);
};
frappe.pages["pdc-dashboard"].refresh = function (wrapper) {
	const d = wrapper.pdc_dashboard;
	if (d && d.loaded_once && !d.loading) d.refresh();
};

const PDC_COLORS = { blue: "#4c7cf3", green: "#2bb673", orange: "#f5a524", red: "#ef5a5a", purple: "#8e6cef", teal: "#22b8c7",
	pink: "#e46aa7", grey: "#9aa5b1", yellow: "#e9c332", navy: "#3a4f7a" };
const STATUS_HEX = { Received: PDC_COLORS.blue, "In Custody": PDC_COLORS.teal, Issued: PDC_COLORS.navy, Delivered: "#5b8def",
	Deposited: PDC_COLORS.orange, "Submitted for Clearance": PDC_COLORS.yellow, Presented: "#d8a72c", Cleared: PDC_COLORS.green,
	Realized: "#1f9d5c", Dishonoured: PDC_COLORS.red, Returned: PDC_COLORS.grey, Replaced: PDC_COLORS.purple, Expired: PDC_COLORS.pink,
	Cancelled: "#c5ccd3" };
const KPI_META = {
	received: { icon: "↘", color: "blue" }, issued: { icon: "↗", color: "navy" }, custody: { icon: "▣", color: "teal" },
	deposited: { icon: "⇪", color: "orange" }, realized: { icon: "✓", color: "green" }, outstanding: { icon: "◷", color: "purple" },
	maturing_today: { icon: "●", color: "red" }, maturing_week: { icon: "◑", color: "orange" }, maturing_month: { icon: "◔", color: "yellow" },
	overdue: { icon: "!", color: "red" }, dishonoured: { icon: "✕", color: "red" }, cancelled: { icon: "⊘", color: "grey" },
};

class PDCDashboard {
	constructor(page, wrapper) {
		this.page = page;
		this.wrapper = $(wrapper);
		this.mode = {};
		this.charts = {};
		this.make();
	}

	make() {
		this.page.set_secondary_action(__("Refresh"), () => this.refresh(), "refresh");
		this.page.add_menu_item(__("Print Dashboard"), () => window.print());
		this.page.add_menu_item(__("PDC Settings"), () => frappe.set_route("Form", "PDC Settings"));
		this.page.add_menu_item(__("Consolidated Register"), () => frappe.set_route("query-report", "PDC Consolidated Register"));
		this.page.add_menu_item(__("Cash Flow Forecast"), () => frappe.set_route("query-report", "PDC Cash Flow Forecast"));
		this.$body = $(`<div class="pdc-dash">
			<div class="pdc-actions"></div>
			<div class="pdc-filters"></div>
			<div class="pdc-meta text-muted"></div>
			<div class="pdc-kpis"></div>
			<div class="pdc-grid">
				${["received_vs_issued", "lifecycle", "maturity", "trends", "customers", "suppliers", "banks", "dishonour"].map((k) => `<div class="pdc-card pdc-chart-card" data-chart="${k}"></div>`).join("")}
			</div>
			<div class="pdc-card pdc-upcoming"></div>
		</div>`).appendTo(this.page.main);
		this.make_actions();
		this.make_filters();
		this.refresh();
	}

	make_actions() {
		const acts = [
			[__("New Received Cheque"), () => frappe.new_doc("Post Dated Cheque", { transaction_type: "Received", party_type: "Customer" }), "primary"],
			[__("New Issued Cheque"), () => frappe.new_doc("Post Dated Cheque", { transaction_type: "Issued", party_type: "Supplier" })],
			[__("Create Deposit Batch"), () => frappe.new_doc("Cheque Deposit")],
			[__("Record Clearance"), () => frappe.new_doc("Cheque Clearance")],
			[__("Record Dishonour"), () => frappe.new_doc("Dishonoured Cheque")],
			[__("Upcoming Maturities"), () => frappe.set_route("query-report", "Upcoming Maturity Report")],
			[__("Outstanding PDCs"), () => this.route_list({ status: ["in", ["Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired"]] }, true)],
		];
		const $a = this.$body.find(".pdc-actions");
		acts.forEach(([label, fn, cls]) => $(`<button class="btn btn-sm ${cls === "primary" ? "btn-primary" : "btn-default"}">${label}</button>`).on("click", fn).appendTo($a));
	}

	make_filters() {
		const $f = this.$body.find(".pdc-filters");
		const today = frappe.datetime.get_today();
		const defs = [
			{ fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company"), default: frappe.defaults.get_user_default("Company") },
			{ fieldname: "from_date", fieldtype: "Date", label: __("From Date"), default: frappe.datetime.add_months(frappe.datetime.month_start(), -5) },
			{ fieldname: "to_date", fieldtype: "Date", label: __("To Date"), default: frappe.datetime.month_end() },
			{ fieldname: "transaction_type", fieldtype: "Select", label: __("Transaction Type"), options: ["", "Received", "Issued"] },
			{ fieldname: "customer", fieldtype: "Link", options: "Customer", label: __("Customer") },
			{ fieldname: "supplier", fieldtype: "Link", options: "Supplier", label: __("Supplier") },
			{ fieldname: "bank", fieldtype: "Link", options: "Bank", label: __("Bank") },
			{ fieldname: "status", fieldtype: "Select", label: __("Cheque Status"), options: ["", "Received", "In Custody", "Issued", "Delivered", "Deposited",
				"Submitted for Clearance", "Presented", "Cleared", "Realized", "Dishonoured", "Returned", "Replaced", "Expired", "Cancelled"] },
			{ fieldname: "currency", fieldtype: "Link", options: "Currency", label: __("Currency") },
		];
		this.filters = {};
		defs.forEach((df) => {
			const $w = $('<div class="pdc-filter"></div>').appendTo($f);
			const ctrl = frappe.ui.form.make_control({ df: { ...df, change: () => this.refresh_debounced() }, parent: $w, render_input: true });
			if (df.default) ctrl.set_value(df.default);
			ctrl.$wrapper.find(".control-label").addClass("small");
			this.filters[df.fieldname] = ctrl;
		});
		$(`<div class="pdc-filter pdc-filter-btn"><button class="btn btn-xs btn-default">${__("Reset")}</button></div>`).appendTo($f).find("button").on("click", () => {
			defs.forEach((df) => this.filters[df.fieldname].set_value(df.default || ""));
		});
		this.refresh_debounced = frappe.utils.debounce(() => this.refresh(), 400);
	}

	get_filters() {
		const v = {};
		Object.entries(this.filters).forEach(([k, c]) => { const val = c.get_value(); if (val) v[k] = val; });
		return v;
	}

	refresh() {
		if (this.loading) return;
		this.loading = true;
		const filters = this.get_filters();
		this.$body.find(".pdc-kpis").html(`<div class="text-muted p-4">${__("Loading…")}</div>`);
		frappe.call({ method: "fibersoft_pdc_management.pdc.dashboard.get_dashboard_data", args: { filters } }).then((r) => {
			this.data = r.message;
			this.currency = this.data.currency;
			this.render_meta();
			this.render_kpis();
			this.render_charts();
			this.render_upcoming();
		}).always(() => { this.loading = false; this.loaded_once = true; });
	}

	fmt(v) { return format_currency(v || 0, this.currency); }

	route_list(extra, ignore_dates) {
		const f = this.get_filters();
		const route = {};
		["company", "transaction_type", "bank", "currency"].forEach((k) => f[k] && (route[k] = f[k]));
		if (f.status && !extra.status) route.status = f.status;
		if (f.customer && !f.supplier) { route.party_type = "Customer"; route.party = f.customer; }
		if (f.supplier && !f.customer) { route.party_type = "Supplier"; route.party = f.supplier; }
		if (!ignore_dates && !extra.maturity_date && !extra.posting_date) route.posting_date = ["between", [f.from_date, f.to_date]];
		Object.assign(route, extra);
		if (extra.docstatus === 2) route.docstatus = 2;
		frappe.route_options = route;
		frappe.set_route("List", "Post Dated Cheque");
	}

	render_meta() {
		const f = this.data.filters;
		this.$body.find(".pdc-meta").html(`${__("Period")}: <b>${frappe.datetime.str_to_user(f.from_date)}</b> – <b>${frappe.datetime.str_to_user(f.to_date)}</b>
			· ${__("Amounts in")} <b>${this.currency || ""}</b> ${f.company ? "" : `· <span class="pdc-text-orange">${__("All companies — select a company for single-currency totals")}</span>`}`);
	}

	render_kpis() {
		const $k = this.$body.find(".pdc-kpis").empty();
		this.data.order.forEach((key) => {
			const k = this.data.kpis[key];
			const meta = KPI_META[key] || {};
			const ch = k.change;
			const change = ch === null || ch === undefined ? `<span class="pdc-kpi-change muted">${k.prev_count === null ? "" : __("no prior data")}</span>`
				: `<span class="pdc-kpi-change ${ch >= 0 ? "up" : "down"}">${ch >= 0 ? "▲" : "▼"} ${Math.abs(ch)}% <span class="muted">${__("vs prev.")}</span></span>`;
			const pct = k.percent !== null && k.percent !== undefined ? `<span class="pdc-chip">${k.percent}%</span>` : "";
			const $c = $(`<div class="pdc-kpi" style="--kc:${PDC_COLORS[meta.color] || PDC_COLORS.blue}" title="${__("Click to open the cheques")}">
				<div class="pdc-kpi-top"><span class="pdc-kpi-icon">${meta.icon || ""}</span><span class="pdc-kpi-label">${k.label}</span>${pct}</div>
				<div class="pdc-kpi-amount">${this.fmt(k.amount)}</div>
				<div class="pdc-kpi-bottom"><span class="pdc-chip strong">${k.count} ${__("cheques")}</span>${change}</div>
				<div class="pdc-kpi-basis">${k.basis || ""}</div>
			</div>`).appendTo($k);
			$c.on("click", () => this.route_list(k.route, !k.route.posting_date && key.startsWith("maturing") || key === "overdue"));
		});
	}

	card_header($card, title, controls = []) {
		const $h = $(`<div class="pdc-card-head"><div class="pdc-card-title">${title}</div><div class="pdc-card-ctrls"></div></div>`).appendTo($card);
		const $c = $h.find(".pdc-card-ctrls");
		controls.forEach((c) => {
			const $b = $(`<button class="btn btn-xs ${c.active ? "btn-primary" : "btn-default"}" title="${c.title || ""}">${c.label}</button>`).appendTo($c);
			$b.on("click", c.action);
		});
		return $h;
	}

	toggle(name, a, b) {
		return [
			{ label: __(a), active: (this.mode[name] || a) === a, action: () => { this.mode[name] = a; this.render_charts(name); } },
			{ label: __(b), active: this.mode[name] === b, action: () => { this.mode[name] = b; this.render_charts(name); } },
		];
	}

	common_ctrls(name, rows) {
		return [
			{ label: "⤢", title: __("Expand"), action: () => this.expand(name) },
			{ label: "⇩", title: __("Download CSV"), action: () => this.download(name, rows) },
		];
	}

	download(name, rows) {
		if (!rows || !rows.length) return frappe.show_alert(__("Nothing to download"));
		frappe.tools.downloadify(rows, null, `pdc_${name}`);
	}

	expand(name) {
		const d = new frappe.ui.Dialog({ title: this.$body.find(`[data-chart="${name}"] .pdc-card-title`).text(), size: "extra-large" });
		d.$wrapper.addClass("pdc-modal");
		d.show();
		const $t = $(d.body).css("min-height", "420px");
		setTimeout(() => this.render_one(name, $t, 380), 150);
	}

	render_charts(only) {
		const names = only ? [only] : ["received_vs_issued", "lifecycle", "maturity", "trends", "customers", "suppliers", "banks", "dishonour"];
		names.forEach((n) => {
			(this.charts[n] || []).forEach((ch) => { try { ch.unbindWindowEvents && ch.unbindWindowEvents(); } catch (e) { /* detached */ } });
			this.charts[n] = [];
			this.current_chart = n;
			const $card = this.$body.find(`[data-chart="${n}"]`).empty();
			this.render_one(n, $card, 250);
		});
	}

	chart(target, cfg, on_select) {
		const el = $('<div class="pdc-chart"></div>').appendTo(target)[0];
		const has = (cfg.data.datasets || []).some((ds) => (ds.values || []).some((v) => v)) || (cfg.data.labels || []).length && cfg.type === "donut";
		if (!has) { $(el).html(`<div class="pdc-empty">${__("No data for the selected filters")}</div>`); return; }
		const is_count = !!this.mode_is_count;
		const chart = new frappe.Chart(el, { animate: 0, axisOptions: { xIsSeries: 0, shortenYAxisNumbers: 1 }, tooltipOptions: { formatTooltipY: (v) => (is_count ? v : this.fmt(v)) }, ...cfg });
		if (on_select) {
			el.classList.add("pdc-clickable");
			el.addEventListener("click", (e) => {
				const t = e.target.closest("[data-point-index]");
				if (t) on_select(parseInt(t.getAttribute("data-point-index"), 10));
			});
		}
		if (this.current_chart) (this.charts[this.current_chart] = this.charts[this.current_chart] || []).push(chart);
		return chart;
	}

	legend($t, items, on_click) {
		const total = items.reduce((s, i) => s + (i.value || 0), 0) || 1;
		const $l = $('<div class="pdc-legend"></div>').appendTo($t);
		items.forEach((i) => $(`<div class="pdc-legend-item"><span class="pdc-dot" style="background:${i.color}"></span><span class="pdc-legend-label">${frappe.utils.escape_html(i.label)}</span>
			<span class="pdc-legend-val">${i.display}</span><span class="pdc-legend-pct">${Math.round((i.value || 0) / total * 100)}%</span></div>`)
			.appendTo($l).on("click", () => on_click && on_click(i)));
	}

	hbars($t, rows, color, on_click) {
		if (!rows.length) return $t.append(`<div class="pdc-empty">${__("No data for the selected filters")}</div>`);
		const max = Math.max(...rows.map((r) => r.amt || 0)) || 1;
		const $w = $('<div class="pdc-hbars"></div>').appendTo($t);
		rows.forEach((r) => {
			const od = r.overdue ? `<span class="pdc-hbar-od" style="width:${(r.overdue / max) * 100}%"></span>` : "";
			$(`<div class="pdc-hbar-row" title="${__("Open cheques of {0}", [frappe.utils.escape_html(r.party_name || r.party)])}">
				<div class="pdc-hbar-label">${frappe.utils.escape_html(r.party_name || r.party)}<span class="text-muted"> · ${r.cnt}</span></div>
				<div class="pdc-hbar-track"><span class="pdc-hbar" style="width:${(r.amt / max) * 100}%;background:${color}"></span>${od}</div>
				<div class="pdc-hbar-val">${fibersoft_pdc.compact(r.amt)}</div></div>`).appendTo($w).on("click", () => on_click(r));
		});
		$t.append(`<div class="pdc-hbar-key small text-muted"><span class="pdc-dot" style="background:${color}"></span>${__("Open amount")}
			<span class="pdc-dot ml-3" style="background:${PDC_COLORS.red}"></span>${__("of which overdue")}</div>`);
	}

	render_one(name, $t, height) {
		const c = this.data.charts;
		const open_statuses = ["Received", "In Custody", "Deposited", "Submitted for Clearance", "Issued", "Delivered", "Presented", "Expired"];
		const months = (idx, src) => { const m = src.months[idx]; return [frappe.datetime.month_start(m + "-01"), frappe.datetime.month_end(m + "-01")]; };
		if (name === "received_vs_issued") {
			const mode = this.mode[name] || "Amount";
			const src = c.received_vs_issued[mode === "Amount" ? "amount" : "count"];
			this.card_header($t, __("Received vs Issued Cheques"), [...this.toggle(name, "Amount", "Count"), ...this.common_ctrls(name,
				[[__("Month"), __("Received"), __("Issued")], ...c.received_vs_issued.labels.map((l, i) => [l, src.Received[i], src.Issued[i]])])]);
			this.mode_is_count = mode === "Count";
			this.chart($t, { type: "bar", height, colors: [PDC_COLORS.blue, PDC_COLORS.navy],
				data: { labels: c.received_vs_issued.labels, datasets: [{ name: __("Received"), values: src.Received }, { name: __("Issued"), values: src.Issued }] } },
			(i) => this.route_list({ posting_date: ["between", months(i, c.received_vs_issued)] }));
		} else if (name === "lifecycle") {
			const mode = this.mode[name] || "Amount";
			const rows = c.lifecycle;
			this.card_header($t, __("PDC Lifecycle Distribution"), [...this.toggle(name, "Amount", "Count"), ...this.common_ctrls(name,
				[[__("Status"), __("Count"), __("Amount")], ...rows.map((r) => [r.status, r.count, r.amount])])]);
			const $row = $('<div class="pdc-split"></div>').appendTo($t);
			const vals = rows.map((r) => (mode === "Amount" ? r.amount : r.count));
			this.mode_is_count = mode === "Count";
			this.chart($('<div class="pdc-split-chart"></div>').appendTo($row), { type: "donut", height, colors: rows.map((r) => STATUS_HEX[r.status] || PDC_COLORS.grey),
				data: { labels: rows.map((r) => __(r.status)), datasets: [{ values: vals }] } });
			this.legend($('<div class="pdc-split-legend"></div>').appendTo($row), rows.map((r, i) => ({ label: __(r.status), value: vals[i], color: STATUS_HEX[r.status],
				display: mode === "Amount" ? fibersoft_pdc.compact(r.amount) : r.count, status: r.status })),
			(i) => this.route_list(i.status === "Cancelled" ? { docstatus: 2 } : { status: i.status }));
		} else if (name === "maturity") {
			const mode = this.mode[name] || "Amount";
			const m = c.maturity;
			const idx = mode === "Amount" ? 1 : 0;
			this.card_header($t, __("Upcoming Maturity Analysis"), [...this.toggle(name, "Amount", "Count"), ...this.common_ctrls(name,
				[[__("Bucket"), __("Received"), __("Issued")], ...m.labels.map((l, i) => [l, m.Received[i][idx], m.Issued[i][idx]])])]);
			this.mode_is_count = mode === "Count";
			this.chart($t, { type: "bar", height, colors: [PDC_COLORS.green, PDC_COLORS.orange],
				data: { labels: m.labels.map((l) => __(l)), datasets: [{ name: __("Receipts"), values: m.Received.map((x) => x[idx]) }, { name: __("Payments"), values: m.Issued.map((x) => x[idx]) }] } },
			(i) => { const [lo, hi] = m.ranges[i]; const t = frappe.datetime.get_today();
				this.route_list({ status: ["in", ["Received", "In Custody", "Issued", "Delivered"]], maturity_date: ["between", [frappe.datetime.add_days(t, lo), frappe.datetime.add_days(t, hi)]] }, true); });
		} else if (name === "trends") {
			const tr = c.trends;
			const type = this.mode[name] === "Bars" ? "bar" : "line";
			this.card_header($t, __("Monthly Cheque Trends"), [...this.toggle(name, "Lines", "Bars"), ...this.common_ctrls(name,
				[[__("Month"), __("Received"), __("Issued"), __("Cleared"), __("Dishonoured")], ...tr.labels.map((l, i) => [l, tr.Received[i], tr.Issued[i], tr.Cleared[i], tr.Dishonoured[i]])])]);
			this.mode_is_count = false;
			this.chart($t, { type, height, colors: [PDC_COLORS.blue, PDC_COLORS.navy, PDC_COLORS.green, PDC_COLORS.red], lineOptions: { regionFill: 0, dotSize: 4 },
				data: { labels: tr.labels, datasets: [{ name: __("Received"), values: tr.Received }, { name: __("Issued"), values: tr.Issued },
					{ name: __("Cleared"), values: tr.Cleared }, { name: __("Dishonoured"), values: tr.Dishonoured }] } },
			(i) => this.route_list({ posting_date: ["between", months(i, tr)] }));
		} else if (name === "customers" || name === "suppliers") {
			const rows = c[name];
			const is_c = name === "customers";
			this.card_header($t, is_c ? __("Customer-wise PDC Exposure (Top 10)") : __("Supplier-wise PDC Obligations (Top 10)"), [
				{ label: __("Report"), action: () => frappe.set_route("query-report", is_c ? "Customer-wise PDC Exposure" : "Supplier-wise PDC Obligations") },
				...this.common_ctrls(name, [[__("Party"), __("Name"), __("Cheques"), __("Open Amount"), __("Overdue")], ...rows.map((r) => [r.party, r.party_name, r.cnt, r.amt, r.overdue])])]);
			this.hbars($t, rows, is_c ? PDC_COLORS.blue : PDC_COLORS.navy, (r) => this.route_list({ party_type: is_c ? "Customer" : "Supplier", party: r.party, status: ["in", open_statuses] }, true));
		} else if (name === "banks") {
			const mode = this.mode[name] || "Amount";
			const rows = c.banks;
			const palette = Object.values(PDC_COLORS);
			this.card_header($t, __("Bank-wise Cheque Distribution"), [...this.toggle(name, "Amount", "Count"), ...this.common_ctrls(name,
				[[__("Bank"), __("Count"), __("Amount")], ...rows.map((r) => [r.bank, r.cnt, r.amt])])]);
			const $row = $('<div class="pdc-split"></div>').appendTo($t);
			const vals = rows.map((r) => (mode === "Amount" ? r.amt : r.cnt));
			this.mode_is_count = mode === "Count";
			this.chart($('<div class="pdc-split-chart"></div>').appendTo($row), { type: "donut", height, colors: palette,
				data: { labels: rows.map((r) => r.bank), datasets: [{ values: vals }] } });
			this.legend($('<div class="pdc-split-legend"></div>').appendTo($row), rows.map((r, i) => ({ label: r.bank, value: vals[i], color: palette[i % palette.length],
				display: mode === "Amount" ? fibersoft_pdc.compact(r.amt) : r.cnt, bank: r.bank })), (i) => i.bank !== __("Not set") && this.route_list({ bank: i.bank }));
		} else if (name === "dishonour") {
			const ds = c.dishonour;
			const view = this.mode[name] || "Reasons";
			this.card_header($t, __("Dishonoured Cheque Analysis"), [...this.toggle(name, "Reasons", "Monthly"),
				{ label: __("Report"), action: () => frappe.set_route("query-report", "Dishonoured Cheques Report") },
				...this.common_ctrls(name, [[__("Reason"), __("Count"), __("Amount")], ...ds.reasons.map((r) => [r.reason, r.count, r.amount])])]);
			if (view === "Reasons") {
				const reds = ["#ef5a5a", "#f5a524", "#e46aa7", "#8e6cef", "#9aa5b1", "#3a4f7a", "#22b8c7"];
				const $row = $('<div class="pdc-split"></div>').appendTo($t);
				this.mode_is_count = false;
				this.chart($('<div class="pdc-split-chart"></div>').appendTo($row), { type: "donut", height, colors: reds,
					data: { labels: ds.reasons.map((r) => __(r.reason)), datasets: [{ values: ds.reasons.map((r) => r.amount) }] } });
				this.legend($('<div class="pdc-split-legend"></div>').appendTo($row), ds.reasons.map((r, i) => ({ label: __(r.reason), value: r.amount, color: reds[i % reds.length],
					display: `${r.count} · ${fibersoft_pdc.compact(r.amount)}` })), () => frappe.set_route("query-report", "Dishonoured Cheques Report"));
			} else {
				this.mode_is_count = false;
				this.chart($t, { type: "axis-mixed", height, colors: [PDC_COLORS.red, PDC_COLORS.navy],
					data: { labels: ds.labels, datasets: [{ name: __("Amount"), values: ds.amount, chartType: "bar" }, { name: __("Count"), values: ds.count, chartType: "line" }] } });
			}
		}
	}

	render_upcoming() {
		const rows = this.data.upcoming || [];
		const $u = this.$body.find(".pdc-upcoming").empty();
		const $h = this.card_header($u, __("Maturities — Overdue & Next 30 Days"), [
			{ label: "🔍", title: __("Search"), action: () => $u.find(".pdc-search").toggle().find("input").focus() },
			{ label: __("Full Report"), action: () => frappe.set_route("query-report", "Upcoming Maturity Report") },
			...this.common_ctrls("upcoming", [[__("Cheque"), __("Type"), __("Party"), __("Cheque No"), __("Maturity"), __("Days"), __("Amount"), __("Status")],
				...rows.map((r) => [r.name, r.transaction_type, r.party_name, r.cheque_no, r.maturity_date, r.days, r.cheque_amount, r.status])])]);
		$h.find(".pdc-card-ctrls .btn").last().prev().hide();
		$(`<div class="pdc-search" style="display:none"><input class="form-control input-sm" placeholder="${__("Search party, cheque no, bank…")}"></div>`).appendTo($u)
			.find("input").on("input", function () {
				const q = this.value.toLowerCase();
				$u.find("tbody tr").each(function () { $(this).toggle($(this).text().toLowerCase().includes(q)); });
			});
		if (!rows.length) return $u.append(`<div class="pdc-empty">${__("No cheques maturing in the next 30 days")}</div>`);
		$u.append(`<div class="pdc-table-wrap"><table class="table table-sm pdc-table"><thead><tr><th>${__("Maturity")}</th><th>${__("Days")}</th><th>${__("Type")}</th>
			<th>${__("Party")}</th><th>${__("Cheque No")}</th><th>${__("Bank")}</th><th class="text-right">${__("Amount")}</th><th>${__("Status")}</th></tr></thead><tbody>
			${rows.map((r) => `<tr data-name="${r.name}" class="${r.days < 0 ? "pdc-row-overdue" : r.days <= 3 ? "pdc-row-urgent" : ""}">
				<td>${frappe.datetime.str_to_user(r.maturity_date)}</td><td><b class="${r.days < 0 ? "pdc-text-red" : r.days <= 3 ? "pdc-text-orange" : ""}">${r.days}</b></td>
				<td>${__(r.transaction_type)}</td><td>${frappe.utils.escape_html(r.party_name || "")}</td><td>${frappe.utils.escape_html(r.cheque_no)}</td>
				<td>${frappe.utils.escape_html(r.bank || "")}</td><td class="text-right">${format_currency(r.cheque_amount, r.currency)}</td><td>${fibersoft_pdc.pill(r.status)}</td></tr>`).join("")}
			</tbody></table></div>`);
		$u.find("tbody tr").on("click", function () { frappe.set_route("Form", "Post Dated Cheque", $(this).data("name")); });
	}
}

frappe.dom.set_style(`
.pdc-dash { padding: 4px 0 30px; }
.pdc-dash .pdc-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.pdc-dash .pdc-filters { display: flex; flex-wrap: wrap; gap: 8px 12px; background: var(--fg-color); border: 1px solid var(--border-color); border-radius: 12px; padding: 8px 12px 0; position: static; }
.pdc-dash .pdc-filter { width: 170px; } .pdc-dash .pdc-filter .form-group { margin-bottom: 8px; }
.pdc-dash .pdc-filter-btn { width: auto; display: flex; align-items: center; padding-bottom: 8px; }
.pdc-dash .pdc-meta { font-size: 12px; margin: 8px 2px 10px; }
.pdc-dash .pdc-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 14px; }
.pdc-dash .pdc-kpi { background: var(--fg-color); border: 1px solid var(--border-color); border-left: 4px solid var(--kc); border-radius: 12px; padding: 12px 14px; cursor: pointer; transition: box-shadow .15s, transform .15s; }
.pdc-dash .pdc-kpi:hover { box-shadow: 0 4px 14px rgba(30,40,60,.08); transform: translateY(-1px); }
.pdc-dash .pdc-kpi-top { display: flex; align-items: center; gap: 8px; }
.pdc-dash .pdc-kpi-icon { width: 24px; height: 24px; border-radius: 7px; display: inline-flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 700; color: var(--kc); background: color-mix(in srgb, var(--kc) 12%, transparent); }
.pdc-dash .pdc-kpi-label { font-size: 12px; font-weight: 600; color: var(--text-muted); flex: 1; }
.pdc-dash .pdc-kpi-amount { font-size: 20px; font-weight: 700; margin: 6px 0 4px; color: var(--text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pdc-dash .pdc-kpi-bottom { display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap; }
.pdc-dash .pdc-kpi-basis { font-size: 10.5px; color: var(--text-light); margin-top: 4px; }
.pdc-dash .pdc-chip { font-size: 11px; padding: 1px 7px; border-radius: 8px; background: var(--subtle-fg); color: var(--text-muted); }
.pdc-dash .pdc-chip.strong { color: var(--text-color); font-weight: 600; }
.pdc-dash .pdc-kpi-change { font-size: 11px; font-weight: 600; } .pdc-dash .pdc-kpi-change.up { color: #1e8449; } .pdc-dash .pdc-kpi-change.down { color: #c0392b; }
.pdc-dash .muted { color: var(--text-light); font-weight: 400; }
.pdc-dash .pdc-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 14px; }
.pdc-dash .pdc-card { background: var(--fg-color); border: 1px solid var(--border-color); border-radius: 12px; padding: 12px 14px; min-width: 0; }
.pdc-card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px; flex-wrap: wrap; }
.pdc-card-title { font-weight: 600; font-size: 13.5px; } .pdc-card-ctrls { display: flex; gap: 4px; flex-wrap: wrap; }
.pdc-clickable rect, .pdc-clickable circle { cursor: pointer; }
.pdc-split-chart .chart-legend, .pdc-split-chart .legend-dataset-text { display: none; }
.pdc-split { display: flex; gap: 10px; align-items: center; } .pdc-split-chart { flex: 1 1 55%; min-width: 0; } .pdc-split-legend { flex: 1 1 45%; max-height: 260px; overflow: auto; }
.pdc-legend-item { display: flex; align-items: center; gap: 6px; padding: 4px 6px; border-radius: 6px; cursor: pointer; font-size: 12px; }
.pdc-legend-item:hover { background: var(--subtle-fg); } .pdc-legend-label { flex: 1; } .pdc-legend-val { font-weight: 600; } .pdc-legend-pct { color: var(--text-muted); width: 34px; text-align: right; }
.pdc-dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 4px; }
.pdc-hbars { max-height: 270px; overflow: auto; padding-right: 4px; }
.pdc-hbar-row { display: grid; grid-template-columns: 38% 1fr 70px; align-items: center; gap: 8px; padding: 5px 4px; cursor: pointer; border-radius: 6px; font-size: 12px; }
.pdc-hbar-row:hover { background: var(--subtle-fg); } .pdc-hbar-label { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pdc-hbar-track { position: relative; height: 12px; background: var(--subtle-fg); border-radius: 6px; overflow: hidden; }
.pdc-hbar { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 6px; } .pdc-hbar-od { position: absolute; left: 0; top: 7px; bottom: 0; background: #ef5a5a; border-radius: 3px; }
.pdc-hbar-val { text-align: right; font-weight: 600; } .pdc-hbar-key { margin-top: 6px; }
.pdc-empty { color: var(--text-muted); text-align: center; padding: 50px 10px; font-size: 12.5px; }
.pdc-table-wrap { max-height: 420px; overflow: auto; } .pdc-table { margin: 0; font-size: 12.5px; } .pdc-table tbody tr { cursor: pointer; }
.pdc-table thead th { position: sticky; top: 0; background: var(--fg-color); z-index: 1; }
.pdc-row-overdue { background: #fff5f5; } .pdc-row-urgent { background: #fffaf0; }
.pdc-search { margin: 4px 0 8px; max-width: 320px; }
.modal.pdc-modal { z-index: 1060; }
@media (max-width: 1200px) { .pdc-dash .pdc-kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 900px) { .pdc-dash .pdc-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } .pdc-dash .pdc-grid { grid-template-columns: 1fr; } }
@media (max-width: 520px) { .pdc-dash .pdc-kpis { grid-template-columns: 1fr; } .pdc-dash .pdc-filter { width: 100%; } .pdc-split { flex-direction: column; } }
@media print { .navbar, .page-head, .pdc-actions, .pdc-filters, .pdc-card-ctrls, .pdc-search { display: none !important; }
	.pdc-dash .pdc-kpis { grid-template-columns: repeat(4, 1fr); } .pdc-dash .pdc-grid { grid-template-columns: repeat(2, 1fr); }
	.pdc-card, .pdc-kpi { break-inside: avoid; } .pdc-table-wrap { max-height: none; } }
`);
