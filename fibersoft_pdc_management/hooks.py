app_name = "fibersoft_pdc_management"
app_title = "Fibersoft PDC Management"
app_publisher = "Fibersoft"
app_description = "Post Dated Cheques lifecycle, custody, clearance, dishonour and accounting for Fibersoft ERP"
app_email = "info@fibersoft.online"
app_license = "MIT"
app_version = "1.0.0"
required_apps = ["erpnext"]

app_include_css = "/assets/fibersoft_pdc_management/css/pdc.css"
app_include_js = "/assets/fibersoft_pdc_management/js/pdc_common.js"

doctype_js = {
	"Sales Invoice": "public/js/invoice_pdc.js",
	"Purchase Invoice": "public/js/invoice_pdc.js",
	"Customer": "public/js/party_pdc.js",
	"Supplier": "public/js/party_pdc.js",
}

override_doctype_dashboards = {
	"Customer": "fibersoft_pdc_management.pdc.overrides.customer_dashboard",
	"Supplier": "fibersoft_pdc_management.pdc.overrides.supplier_dashboard",
}

doc_events = {
	"Journal Entry": {
		"before_cancel": "fibersoft_pdc_management.pdc.overrides.protect_pdc_entry",
		"on_trash": "fibersoft_pdc_management.pdc.overrides.protect_pdc_entry",
	},
}

scheduler_events = {
	"cron": {
		"15 7 * * *": ["fibersoft_pdc_management.pdc.notifications.daily_jobs"],
	},
	"hourly": ["fibersoft_pdc_management.pdc.notifications.refresh_days_to_maturity"],
}

fixtures = [{"dt": "Role", "filters": [["name", "in", [
	"PDC User", "PDC Data Entry", "PDC Officer", "PDC Manager", "PDC Approver", "PDC Auditor", "PDC Read Only"]]]}]

before_install = "fibersoft_pdc_management.install.before_install"
after_install = "fibersoft_pdc_management.install.after_install"
after_migrate = "fibersoft_pdc_management.install.after_migrate"
before_uninstall = "fibersoft_pdc_management.install.before_uninstall"

global_search_doctypes = {"Default": [{"doctype": "Post Dated Cheque", "index": 30}]}

standard_queries = {}
