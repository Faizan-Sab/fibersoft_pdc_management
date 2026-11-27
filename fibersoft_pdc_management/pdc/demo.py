"""Sample data for evaluating the PDC module on a TEST site.

	bench --site <test-site> execute fibersoft_pdc_management.pdc.demo.create_demo_data \
		--kwargs "{'company': 'Your Test Company', 'confirm': 1}"

Creates demo customers, suppliers, invoices and ~30 cheques spread across every lifecycle
stage (received, in custody, deposited, realized, dishonoured, replaced, returned, issued,
delivered, cleared, overdue).  Never run it on a live company.
"""

import random

import frappe
from frappe import _
from frappe.utils import add_days, nowdate, flt

from fibersoft_pdc_management.pdc.constants import METHOD_CLEARING


def _account(company, name, root, parent_name, account_type=""):
	abbr = frappe.get_cached_value("Company", company, "abbr")
	full = f"{name} - {abbr}"
	if frappe.db.exists("Account", full):
		return full
	parent = frappe.db.get_value("Account", {"company": company, "is_group": 1, "account_name": parent_name}) or \
		frappe.db.get_value("Account", {"company": company, "is_group": 1, "root_type": root}, order_by="lft desc")
	return frappe.get_doc({"doctype": "Account", "account_name": name, "parent_account": parent, "company": company,
		"root_type": root, "account_type": account_type}).insert(ignore_permissions=True).name


def ensure_setup(company):
	ccy = frappe.get_cached_value("Company", company, "default_currency")
	accs = {
		"pdc_received_account": _account(company, "PDC Received - Cheques in Hand", "Asset", "Current Assets"),
		"pdc_issued_account": _account(company, "PDC Payable - Issued Cheques", "Liability", "Current Liabilities"),
		"pdc_clearing_account": _account(company, "Cheques Clearing", "Asset", "Current Assets"),
		"bank_charges_account": _account(company, "Bank Charges - PDC", "Expense", "Indirect Expenses", "Chargeable"),
		"withholding_tax_account": _account(company, "Withholding Tax Receivable", "Asset", "Current Assets"),
	}
	s = frappe.get_single("PDC Settings")
	if not any(r.company == company for r in s.account_mappings):
		s.append("account_mappings", {"company": company, **accs})
	s.default_company = s.default_company or company
	s.accounting_method = s.accounting_method or METHOD_CLEARING
	s.require_approval_issuance = 0
	s.save(ignore_permissions=True)
	for b in ("Meezan Bank", "Habib Bank Limited", "MCB Bank", "Allied Bank", "Bank Alfalah", "United Bank Limited"):
		if not frappe.db.exists("Bank", b):
			frappe.get_doc({"doctype": "Bank", "bank_name": b}).insert(ignore_permissions=True)
	gl = frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0, "account_currency": ccy}, "name")
	if not gl:
		gl = _account(company, "PDC Demo Bank", "Asset", "Bank Accounts", "Bank")
	ba = frappe.db.get_value("Bank Account", {"company": company, "is_company_account": 1, "account": gl})
	if not ba:
		ba = frappe.get_doc({"doctype": "Bank Account", "account_name": "Main Current Account", "bank": "Meezan Bank",
			"is_company_account": 1, "company": company, "account": gl}).insert(ignore_permissions=True).name
	return ba, ccy


def _party(doctype, name, company):
	if not frappe.db.exists(doctype, name):
		d = frappe.new_doc(doctype)
		if doctype == "Customer":
			d.update({"customer_name": name, "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}) or "All Customer Groups",
				"territory": frappe.db.get_value("Territory", {"is_group": 0}) or "All Territories"})
		else:
			d.update({"supplier_name": name, "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}) or "All Supplier Groups"})
		d.insert(ignore_permissions=True)
	return name


def _item():
	code = "PDC-DEMO-SERVICE"
	if not frappe.db.exists("Item", code):
		frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": "PDC Demo Service", "is_stock_item": 0,
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}) or "All Item Groups", "stock_uom": "Nos"}).insert(ignore_permissions=True)
	return code


def _invoice(doctype, party, company, amount, days_ago):
	inv = frappe.new_doc(doctype)
	inv.company = company
	inv.set("customer" if doctype == "Sales Invoice" else "supplier", party)
	inv.posting_date = add_days(nowdate(), -days_ago)
	inv.set_posting_time = 1
	inv.due_date = add_days(inv.posting_date, 30)
	if doctype == "Purchase Invoice":
		inv.bill_no = frappe.generate_hash(length=6)
	ccy = frappe.get_cached_value("Company", company, "default_currency")
	inv.update({"currency": ccy, "conversion_rate": 1, "price_list_currency": ccy, "plc_conversion_rate": 1})
	inv.append("items", {"item_code": _item(), "qty": 1, "rate": amount})
	inv.insert(ignore_permissions=True)
	inv.submit()
	return inv.name


@frappe.whitelist()
def create_demo_data(company, confirm=0):
	frappe.only_for("System Manager")
	if not int(confirm):
		frappe.throw(_("Pass confirm=1. Demo data creates invoices and ledger entries — use a test site only."))
	random.seed(7)
	ba, ccy = ensure_setup(company)
	banks = ["Meezan Bank", "Habib Bank Limited", "MCB Bank", "Allied Bank", "Bank Alfalah", "United Bank Limited"]
	customers = [_party("Customer", n, company) for n in ("Al-Noor Traders", "Crescent Garments", "Punjab Packaging Co", "Rehman Electronics", "Zubair & Sons", "Gulberg Mobiles")]
	suppliers = [_party("Supplier", n, company) for n in ("Sapphire Fibres", "Indus Film Industries", "Karachi Polymers", "Lahore Logistics")]
	made = []

	def cheque(tt, party, amount, mat, inv=None, purpose=None):
		doc = frappe.get_doc({"doctype": "Post Dated Cheque", "transaction_type": tt, "company": company,
			"party_type": "Customer" if tt == "Received" else "Supplier", "party": party,
			"purpose": purpose or ("Against Invoices" if inv else "Advance"), "posting_date": add_days(nowdate(), -random.randint(5, 60)),
			"cheque_date": add_days(nowdate(), mat), "maturity_date": add_days(nowdate(), mat), "currency": ccy, "cheque_amount": amount,
			"cheque_no": str(random.randint(10000000, 99999999)), "bank": random.choice(banks), "bank_branch": "Main Branch",
			"company_bank_account": ba if tt == "Issued" else None,
			"allocations": [{"reference_doctype": "Sales Invoice" if tt == "Received" else "Purchase Invoice", "reference_name": inv,
				"allocated_amount": amount}] if inv else []})
		doc.posting_date = min(doc.posting_date, doc.cheque_date)
		doc.insert(ignore_permissions=True)
		doc.submit()
		made.append(doc.name)
		return doc

	def deposit(chs, days_ago=2):
		d = frappe.get_doc({"doctype": "Cheque Deposit", "company": company, "deposit_date": add_days(nowdate(), -days_ago),
			"bank_account": ba, "deposit_slip_no": f"DS-{random.randint(1000, 9999)}", "cheques": [{"cheque": c.name} for c in chs]})
		d.insert(ignore_permissions=True)
		d.submit()
		return d

	def clear(chs, tt="Received", dep=None, charges=0):
		c = frappe.get_doc({"doctype": "Cheque Clearance", "company": company, "transaction_type": tt, "clearance_date": nowdate(),
			"bank_account": ba, "cheque_deposit": dep, "bank_reference": f"BR{random.randint(100000, 999999)}",
			"items": [{"cheque": x.name, "realized_amount": flt(x.cheque_amount) - (charges if tt == "Received" else 0), "bank_charges": charges} for x in chs]})
		c.insert(ignore_permissions=True)
		c.submit()

	# received cheques across the lifecycle
	r = []
	for i, mat in enumerate([-12, -4, 0, 2, 5, 9, 14, 21, 35, 48, 66, 85]):
		cust = customers[i % len(customers)]
		amt = random.choice([45000, 78000, 125000, 150000, 210000, 98500, 330000])
		inv = _invoice("Sales Invoice", cust, company, amt, random.randint(10, 80)) if i % 3 != 2 else None
		r.append(cheque("Received", cust, amt, mat, inv))
	r[3].transfer_custody("Finance Dept Safe", "Finance Department", None, "Moved to safe")
	dep = deposit(r[0:3])
	dep.submit_for_clearance()
	clear(r[0:2], dep=dep.name, charges=150)
	from fibersoft_pdc_management.pdc.api import _make_dishonour
	ds = _make_dishonour(frappe.get_doc("Post Dated Cheque", r[2].name))
	ds.update({"dishonour_date": nowdate(), "dishonour_reason": "Insufficient Funds", "bank_charges": 500, "bank_account": ba, "follow_up_date": add_days(nowdate(), 3)})
	ds.insert(ignore_permissions=True)
	ds.submit()
	rep = frappe.get_doc({"doctype": "Cheque Replacement", "original_cheque": r[2].name, "replacement_date": nowdate(),
		"replacement_reason": "Dishonoured", "new_cheque_no": str(random.randint(10000000, 99999999)), "new_bank": "MCB Bank",
		"new_cheque_date": add_days(nowdate(), 20), "new_amount": r[2].cheque_amount, "transfer_allocations": 1})
	rep.insert(ignore_permissions=True)
	rep.submit()
	ret = frappe.get_doc({"doctype": "Cheque Return", "cheque": r[11].name, "return_date": nowdate(), "return_reason": "Party Request",
		"counterparty_person": "Customer representative", "recipient_acknowledged": 1})
	ret.insert(ignore_permissions=True)
	ret.submit()
	dep2 = deposit(r[4:6], days_ago=1)
	frappe.get_doc("Post Dated Cheque", r[1].name)

	# issued cheques
	iss = []
	for i, mat in enumerate([-6, 1, 4, 10, 18, 30, 45, 60]):
		sup = suppliers[i % len(suppliers)]
		amt = random.choice([60000, 95000, 140000, 175000, 260000])
		inv = _invoice("Purchase Invoice", sup, company, amt, random.randint(10, 70)) if i % 2 == 0 else None
		iss.append(cheque("Issued", sup, amt, mat, inv))
	iss[1].mark_delivered("Supplier representative", nowdate(), 1)
	clear([iss[0]], tt="Issued")
	iss[2].mark_presented(nowdate())
	frappe.db.commit()
	return {"cheques": len(made), "deposit_batches": [dep.name, dep2.name]}
