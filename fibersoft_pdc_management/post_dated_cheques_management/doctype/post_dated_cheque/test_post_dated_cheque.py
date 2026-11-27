"""End-to-end financial tests of the PDC lifecycle (mandatory testing scenarios)."""

import frappe
from frappe.tests.utils import FrappeTestCase, change_settings
from frappe.utils import add_days, flt, nowdate

from fibersoft_pdc_management.pdc.constants import METHOD_MEMO, METHOD_CLEARING, METHOD_ADVANCED

COMPANY = "_Test Company"
ABBR = "_TC"
test_dependencies = ["Company", "Customer", "Supplier", "Item", "Cost Center", "Account"]


def gl_balance(account, voucher_filter=None):
	return flt(frappe.db.sql("""select sum(debit - credit) from `tabGL Entry` where account=%s and is_cancelled=0""", account)[0][0])


def outstanding(dt, name):
	return flt(frappe.db.get_value(dt, name, "outstanding_amount"))


def make_account(name, parent, root_type, account_type=""):
	full = f"{name} - {ABBR}"
	if not frappe.db.exists("Account", full):
		frappe.get_doc({"doctype": "Account", "account_name": name, "parent_account": parent, "company": COMPANY,
			"account_type": account_type, "root_type": root_type}).insert(ignore_permissions=True)
	return full


def setup_pdc(method=METHOD_CLEARING, approval_issue=0):
	parent_asset = frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1, "account_name": "Current Assets"})
	parent_liab = frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1, "account_name": "Current Liabilities"})
	parent_exp = frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1, "root_type": "Expense", "account_name": "Indirect Expenses"}) \
		or frappe.db.get_value("Account", {"company": COMPANY, "is_group": 1, "root_type": "Expense"})
	recv = make_account("PDC Received", parent_asset, "Asset")
	pay = make_account("PDC Payable", parent_liab, "Liability")
	clr = make_account("Cheques Clearing", parent_asset, "Asset")
	chg = make_account("PDC Bank Charges", parent_exp, "Expense", "Chargeable")
	wht = make_account("PDC WHT Receivable", parent_asset, "Asset")
	if not frappe.db.exists("Bank", "_PDC Test Bank"):
		frappe.get_doc({"doctype": "Bank", "bank_name": "_PDC Test Bank"}).insert(ignore_permissions=True)
	bank_gl = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Bank", "is_group": 0, "account_currency": "INR"}, "name")
	ba_name = frappe.db.get_value("Bank Account", {"account_name": "PDC Main", "bank": "_PDC Test Bank"})
	if not ba_name:
		ba = frappe.get_doc({"doctype": "Bank Account", "account_name": "PDC Main", "bank": "_PDC Test Bank",
			"is_company_account": 1, "company": COMPANY, "account": bank_gl}).insert(ignore_permissions=True)
		ba_name = ba.name
	s = frappe.get_single("PDC Settings")
	s.accounting_method = method
	s.default_company = COMPANY
	s.set("account_mappings", [])
	s.append("account_mappings", {"company": COMPANY, "pdc_received_account": recv, "pdc_issued_account": pay,
		"pdc_clearing_account": clr, "bank_charges_account": chg, "withholding_tax_account": wht})
	s.require_approval_receipt = 0
	s.require_approval_issuance = approval_issue
	s.require_approval_deposit = s.require_approval_clearance = s.require_approval_dishonour = 0
	s.allow_partial_clearance = 1
	s.allow_replacement = 1
	s.reopen_invoices_on_dishonour = 1
	s.save(ignore_permissions=True)
	return frappe._dict(recv=recv, pay=pay, clr=clr, chg=chg, wht=wht, bank_gl=bank_gl, bank_account=ba_name)


_seq = [1000]


def cheque_no():
	_seq[0] += 1
	return f"T{frappe.generate_hash(length=4)}{_seq[0]}"


def make_si(amount):
	from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
	return create_sales_invoice(qty=1, rate=amount, company=COMPANY, debit_to=f"Debtors - {ABBR}",
		cost_center=f"Main - {ABBR}", warehouse=f"Stores - {ABBR}", income_account=f"Sales - {ABBR}",
		expense_account=f"Cost of Goods Sold - {ABBR}", update_stock=0)


def make_pi(amount):
	from erpnext.accounts.doctype.purchase_invoice.test_purchase_invoice import make_purchase_invoice
	return make_purchase_invoice(qty=1, rate=amount, company=COMPANY, credit_to=f"Creditors - {ABBR}",
		cost_center=f"Main - {ABBR}", warehouse=f"Stores - {ABBR}", expense_account=f"Cost of Goods Sold - {ABBR}")


def make_cheque(tt="Received", amount=1000, allocations=None, submit=True, party=None, bank_account=None, **kw):
	doc = frappe.get_doc({
		"doctype": "Post Dated Cheque", "transaction_type": tt, "company": COMPANY,
		"party_type": "Customer" if tt == "Received" else "Supplier",
		"party": party or ("_Test Customer" if tt == "Received" else "_Test Supplier"),
		"purpose": "Against Invoices" if allocations else "Advance",
		"posting_date": nowdate(), "cheque_date": add_days(nowdate(), 10), "maturity_date": add_days(nowdate(), 10),
		"currency": "INR", "cheque_amount": amount, "cheque_no": kw.pop("cheque_no", None) or cheque_no(),
		"bank": "_PDC Test Bank", "company_bank_account": bank_account,
		"allocations": [{"reference_doctype": dt, "reference_name": n, "allocated_amount": a} for dt, n, a in (allocations or [])],
	})
	doc.update(kw)
	doc.insert()
	if submit:
		doc.submit()
	return doc


def deposit(cheques, accs):
	d = frappe.get_doc({"doctype": "Cheque Deposit", "company": COMPANY, "deposit_date": nowdate(),
		"bank_account": accs.bank_account, "deposit_slip_no": "SLIP-1",
		"cheques": [{"cheque": c.name} for c in cheques]})
	d.insert()
	d.submit()
	return d


def clear(cheques, accs, tt="Received", charges=0, deposit_name=None):
	c = frappe.get_doc({"doctype": "Cheque Clearance", "company": COMPANY, "transaction_type": tt, "clearance_date": nowdate(),
		"bank_account": accs.bank_account, "cheque_deposit": deposit_name, "bank_reference": "BR-1",
		"items": [{"cheque": ch.name, "realized_amount": flt(ch.cheque_amount) - (charges if tt == "Received" else 0),
			"bank_charges": charges} for ch in cheques]})
	c.insert()
	c.submit()
	return c


def dishonour(cheque, charges=0, accs=None):
	d = frappe.get_doc({"doctype": "Dishonoured Cheque", "cheque": cheque.name, "dishonour_date": nowdate(),
		"dishonour_reason": "Insufficient Funds", "bank_charges": charges, "bank_account": accs.bank_account if accs else None})
	d.insert()
	d.submit()
	return d


def status(c):
	return frappe.db.get_value("Post Dated Cheque", c.name, "status")


def je_count(cheque, event=None):
	f = {"pdc_cheque": cheque.name, "docstatus": 1}
	if event:
		f["pdc_event"] = event
	return frappe.db.count("Journal Entry", f)


class TestPostDatedCheque(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.accs = setup_pdc(METHOD_CLEARING)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	# 1 + 2: receive and allocate against multiple invoices
	def test_receive_and_allocate_multiple_invoices(self):
		si1, si2 = make_si(1000), make_si(500)
		recv_before = gl_balance(self.accs.recv)
		ch = make_cheque(amount=1200, allocations=[("Sales Invoice", si1.name, 1000), ("Sales Invoice", si2.name, 200)])
		self.assertEqual(status(ch), "Received")
		self.assertEqual(outstanding("Sales Invoice", si1.name), 0)
		self.assertEqual(outstanding("Sales Invoice", si2.name), 300)
		self.assertEqual(flt(gl_balance(self.accs.recv) - recv_before), 1200)
		self.assertEqual(je_count(ch, "Receipt"), 1)
		ch.reload()
		self.assertEqual(ch.unallocated_amount, 0)
		self.assertEqual(ch.gl_position_account, self.accs.recv)

	def test_over_allocation_blocked(self):
		si = make_si(300)
		with self.assertRaises(frappe.ValidationError):
			make_cheque(amount=1000, allocations=[("Sales Invoice", si.name, 400)])
		with self.assertRaises(frappe.ValidationError):
			make_cheque(amount=200, allocations=[("Sales Invoice", si.name, 300)])

	def test_duplicate_cheque_number_blocked(self):
		no = cheque_no()
		make_cheque(amount=100, cheque_no=no)
		with self.assertRaises(frappe.ValidationError):
			make_cheque(amount=100, cheque_no=no, submit=False)

	def test_receiving_does_not_touch_bank(self):
		bank_before = gl_balance(self.accs.bank_gl)
		make_cheque(amount=750)
		self.assertEqual(gl_balance(self.accs.bank_gl), bank_before)

	# 3 + 4 + 5: deposit batch, partial clearance, realization
	def test_deposit_batch_partial_clearance_and_realization(self):
		si = make_si(900)
		c1 = make_cheque(amount=400, allocations=[("Sales Invoice", si.name, 400)])
		c2 = make_cheque(amount=300)
		c3 = make_cheque(amount=200)
		bank_before, recv_before = gl_balance(self.accs.bank_gl), gl_balance(self.accs.recv)
		dep = deposit([c1, c2, c3], self.accs)
		self.assertEqual(dep.total_cheques, 3)
		self.assertEqual(flt(dep.total_amount), 900)
		self.assertEqual(status(c1), "Deposited")
		self.assertEqual(gl_balance(self.accs.bank_gl), bank_before)  # deposit is not realization
		dep.submit_for_clearance()
		self.assertEqual(status(c2), "Submitted for Clearance")
		clear([c1, c2], self.accs, charges=10, deposit_name=dep.name)
		dep.reload()
		self.assertEqual(dep.status, "Partially Cleared")
		self.assertEqual(dep.cleared_count, 2)
		self.assertEqual(dep.pending_count, 1)
		self.assertEqual(status(c1), "Realized")
		self.assertEqual(flt(gl_balance(self.accs.bank_gl) - bank_before), 680)  # 700 - 2 x 10 charges
		self.assertEqual(flt(gl_balance(self.accs.recv) - recv_before), -700)
		self.assertEqual(gl_balance(self.accs.chg) >= 20, True)
		self.assertEqual(outstanding("Sales Invoice", si.name), 500)
		self.assertEqual(je_count(c1, "Clearance"), 1)
		clear([c3], self.accs, deposit_name=dep.name)
		dep.reload()
		self.assertEqual(dep.status, "Cleared")

	def test_realized_amount_must_reconcile(self):
		c = make_cheque(amount=500)
		deposit([c], self.accs)
		doc = frappe.get_doc({"doctype": "Cheque Clearance", "company": COMPANY, "transaction_type": "Received",
			"clearance_date": nowdate(), "bank_account": self.accs.bank_account,
			"items": [{"cheque": c.name, "realized_amount": 450}]})
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_cannot_clear_undeposited_received_cheque(self):
		c = make_cheque(amount=500)
		doc = frappe.get_doc({"doctype": "Cheque Clearance", "company": COMPANY, "transaction_type": "Received",
			"clearance_date": nowdate(), "bank_account": self.accs.bank_account,
			"items": [{"cheque": c.name, "realized_amount": 500}]})
		self.assertRaises(frappe.ValidationError, doc.insert)

	# memo-only method
	def test_memo_method(self):
		setup_pdc(METHOD_MEMO)
		si = make_si(600)
		c = make_cheque(amount=600, allocations=[("Sales Invoice", si.name, 600)])
		self.assertEqual(je_count(c), 0)
		self.assertEqual(outstanding("Sales Invoice", si.name), 600)  # not settled until realization
		# a second cheque cannot be allocated to the same (pending) invoice amount
		with self.assertRaises(frappe.ValidationError):
			make_cheque(amount=100, allocations=[("Sales Invoice", si.name, 100)])
		bank_before = gl_balance(self.accs.bank_gl)
		deposit([c], self.accs)
		self.assertEqual(je_count(c), 0)
		clear([c], self.accs)
		self.assertEqual(outstanding("Sales Invoice", si.name), 0)
		self.assertEqual(flt(gl_balance(self.accs.bank_gl) - bank_before), 600)
		self.assertEqual(je_count(c), 1)

	# advanced method: deposit moves to clearing
	def test_advanced_method(self):
		setup_pdc(METHOD_ADVANCED)
		c = make_cheque(amount=800)
		clr_before = gl_balance(self.accs.clr)
		deposit([c], self.accs)
		self.assertEqual(flt(gl_balance(self.accs.clr) - clr_before), 800)
		c.reload()
		self.assertEqual(c.gl_position_account, self.accs.clr)
		clear([c], self.accs)
		self.assertEqual(flt(gl_balance(self.accs.clr) - clr_before), 0)
		self.assertEqual(je_count(c), 3)

	# 6 + 7: issued cheques with approval and clearance
	def test_issue_and_clear_supplier_cheque(self):
		setup_pdc(METHOD_CLEARING, approval_issue=1)
		pi = make_pi(700)
		bank_before, pay_before = gl_balance(self.accs.bank_gl), gl_balance(self.accs.pay)
		c = make_cheque("Issued", amount=700, allocations=[("Purchase Invoice", pi.name, 700)], submit=False,
			bank_account=self.accs.bank_account)
		self.assertRaises(frappe.ValidationError, c.submit)  # approval required
		c.reload()
		c.approve()
		c.reload()
		self.assertEqual(c.status, "Approved")
		c.submit()
		self.assertEqual(status(c), "Issued")
		self.assertEqual(outstanding("Purchase Invoice", pi.name), 0)
		self.assertEqual(gl_balance(self.accs.bank_gl), bank_before)  # issuing never touches the bank
		self.assertEqual(flt(gl_balance(self.accs.pay) - pay_before), -700)
		c.reload()
		c.mark_delivered("Supplier rep", acknowledged=1)
		self.assertEqual(status(c), "Delivered")
		clear([c], self.accs, tt="Issued")
		self.assertEqual(status(c), "Cleared")
		self.assertEqual(flt(gl_balance(self.accs.bank_gl) - bank_before), -700)
		self.assertEqual(flt(gl_balance(self.accs.pay) - pay_before), 0)

	# 8 + 9: dishonour and reversal
	def test_dishonour_after_deposit_reopens_invoices(self):
		si1, si2 = make_si(500), make_si(300)
		c = make_cheque(amount=800, allocations=[("Sales Invoice", si1.name, 500), ("Sales Invoice", si2.name, 300)])
		recv_before = gl_balance(self.accs.recv)
		deposit([c], self.accs)
		d = dishonour(c, charges=25, accs=self.accs)
		self.assertEqual(status(c), "Dishonoured")
		self.assertEqual(outstanding("Sales Invoice", si1.name), 500)
		self.assertEqual(outstanding("Sales Invoice", si2.name), 300)
		self.assertEqual(flt(gl_balance(self.accs.recv) - recv_before), -800)
		self.assertTrue(d.reversal_journal_entry and d.charges_journal_entry)
		self.assertEqual(je_count(c, "Reversal"), 1)
		c.reload()
		self.assertEqual(c.dishonour_count, 1)
		self.assertFalse(c.party_settled)
		# duplicate reversal prevented
		with self.assertRaises(frappe.ValidationError):
			dishonour(c)
		self.assertEqual(je_count(c, "Reversal"), 1)

	def test_dishonour_after_realization(self):
		si = make_si(400)
		c = make_cheque(amount=400, allocations=[("Sales Invoice", si.name, 400)])
		bank_before = gl_balance(self.accs.bank_gl)
		dep = deposit([c], self.accs)
		clear([c], self.accs, deposit_name=dep.name)
		self.assertEqual(flt(gl_balance(self.accs.bank_gl) - bank_before), 400)
		dishonour(c)
		self.assertEqual(flt(gl_balance(self.accs.bank_gl) - bank_before), 0)
		self.assertEqual(outstanding("Sales Invoice", si.name), 400)
		dep.reload()
		self.assertEqual(dep.status, "Dishonoured")

	def test_dishonour_cancel_restores(self):
		si = make_si(250)
		c = make_cheque(amount=250, allocations=[("Sales Invoice", si.name, 250)])
		deposit([c], self.accs)
		d = dishonour(c)
		self.assertEqual(outstanding("Sales Invoice", si.name), 250)
		d.reload()
		d.cancel()
		self.assertEqual(status(c), "Deposited")
		self.assertEqual(outstanding("Sales Invoice", si.name), 0)
		c.reload()
		self.assertEqual(c.gl_position_account, self.accs.recv)

	# 10: replacement
	def test_replacement_of_dishonoured_cheque(self):
		si = make_si(600)
		c = make_cheque(amount=600, allocations=[("Sales Invoice", si.name, 600)])
		deposit([c], self.accs)
		d = dishonour(c)
		r = frappe.get_doc({"doctype": "Cheque Replacement", "original_cheque": c.name, "replacement_date": nowdate(),
			"replacement_reason": "Dishonoured", "new_cheque_no": cheque_no(), "new_cheque_date": add_days(nowdate(), 20),
			"new_amount": 600, "new_bank": "_PDC Test Bank", "transfer_allocations": 1})
		r.insert()
		r.submit()
		self.assertEqual(status(c), "Replaced")
		new = frappe.get_doc("Post Dated Cheque", r.new_cheque)
		self.assertEqual(new.status, "Received")
		self.assertEqual(new.original_cheque, c.name)
		self.assertEqual(new.dishonour_count, 0)  # nothing inherited from the original lifecycle
		self.assertFalse(new.cheque_deposit or new.dishonoured_cheque or new.cheque_replacement)
		self.assertEqual(new.gl_position_account, self.accs.recv)
		self.assertEqual(len(new.allocations), 1)
		self.assertEqual(outstanding("Sales Invoice", si.name), 0)  # settled once, not twice
		self.assertEqual(frappe.db.get_value("Dishonoured Cheque", d.name, "recovery_status"), "Replaced")
		from fibersoft_pdc_management.pdc.api import get_replacement_chain
		self.assertEqual([x.name for x in get_replacement_chain(new.name)], [c.name, new.name])
		# cancelling the replacement restores the original
		r.reload()
		r.cancel()
		self.assertEqual(status(c), "Dishonoured")
		self.assertEqual(frappe.db.get_value("Post Dated Cheque", new.name, "docstatus"), 2)
		self.assertEqual(outstanding("Sales Invoice", si.name), 600)

	def test_replacement_before_deposit_no_double_outstanding(self):
		si = make_si(500)
		c = make_cheque(amount=500, allocations=[("Sales Invoice", si.name, 500)])
		r = frappe.get_doc({"doctype": "Cheque Replacement", "original_cheque": c.name, "replacement_date": nowdate(),
			"replacement_reason": "Rescheduling / Date Change", "new_cheque_no": cheque_no(),
			"new_cheque_date": add_days(nowdate(), 40), "new_amount": 500, "transfer_allocations": 1})
		r.insert()
		r.submit()
		self.assertEqual(outstanding("Sales Invoice", si.name), 0)
		self.assertEqual(flt(frappe.db.get_value("Post Dated Cheque", c.name, "gl_position_amount")), 0)

	# 11: return
	def test_return_cheque(self):
		si = make_si(350)
		c = make_cheque(amount=350, allocations=[("Sales Invoice", si.name, 350)])
		recv_before = gl_balance(self.accs.recv)
		r = frappe.get_doc({"doctype": "Cheque Return", "cheque": c.name, "return_date": nowdate(),
			"return_reason": "Party Request", "counterparty_person": "Mr. Ali", "recipient_acknowledged": 1})
		r.insert()
		r.submit()
		self.assertEqual(status(c), "Returned")
		self.assertEqual(outstanding("Sales Invoice", si.name), 350)
		self.assertEqual(flt(gl_balance(self.accs.recv) - recv_before), -350)
		r.reload()
		r.cancel()
		self.assertEqual(status(c), "Received")
		self.assertEqual(outstanding("Sales Invoice", si.name), 0)

	def test_cannot_return_realized_cheque(self):
		c = make_cheque(amount=100)
		deposit([c], self.accs)
		clear([c], self.accs)
		r = frappe.get_doc({"doctype": "Cheque Return", "cheque": c.name, "return_date": nowdate(), "return_reason": "Other"})
		self.assertRaises(frappe.ValidationError, r.insert)

	# 12: cancel
	def test_cancel_cheque(self):
		si = make_si(450)
		c = make_cheque(amount=450, allocations=[("Sales Invoice", si.name, 450)])
		c.reload()
		self.assertRaises(frappe.ValidationError, c.cancel)  # remarks required
		c.reload()
		c.cancellation_remarks = "Entered in error"
		c.cancel()
		self.assertEqual(status(c), "Cancelled")
		self.assertEqual(outstanding("Sales Invoice", si.name), 450)
		self.assertEqual(je_count(c), 0)

	def test_cannot_cancel_deposited_cheque(self):
		c = make_cheque(amount=100)
		deposit([c], self.accs)
		c.reload()
		c.cancellation_remarks = "x"
		self.assertRaises(frappe.ValidationError, c.cancel)

	def test_generated_entry_is_protected(self):
		c = make_cheque(amount=100)
		je = frappe.get_doc("Journal Entry", {"pdc_cheque": c.name})
		self.assertRaises(frappe.ValidationError, je.cancel)

	# 13: duplicate accounting
	def test_no_duplicate_accounting_entries(self):
		c = make_cheque(amount=100)
		from fibersoft_pdc_management.pdc import accounting
		c.reload()
		self.assertIsNone(accounting.post_receipt(c))  # idempotent
		self.assertEqual(je_count(c, "Receipt"), 1)
		dep = deposit([c], self.accs)
		clear([c], self.accs, deposit_name=dep.name)
		with self.assertRaises(frappe.ValidationError):
			clear([c], self.accs, deposit_name=dep.name)
		self.assertEqual(je_count(c, "Clearance"), 1)
		ledger = frappe.db.sql("""select voucher_no, account, count(*) n from `tabGL Entry` where is_cancelled=0 and voucher_no in
			(select name from `tabJournal Entry` where pdc_cheque=%s) group by voucher_no, account, debit, credit having n > 1""", c.name)
		self.assertFalse(ledger)

	def test_advance_dishonour_reconciles(self):
		c = make_cheque(amount=900)  # unallocated -> customer advance
		deposit([c], self.accs)
		dishonour(c)
		c.reload()
		self.assertFalse(c.party_settled)
		self.assertEqual(flt(c.gl_position_amount), 0)
		# no stale open advance / debit items left in the payment ledger
		open_items = frappe.db.sql("""select against_voucher_no, sum(amount) amt from `tabPayment Ledger Entry`
			where delinked = 0 and voucher_no in (select name from `tabJournal Entry` where pdc_cheque=%s and docstatus=1)
			group by against_voucher_no having abs(sum(amount)) > 0.01""", c.name, as_dict=True)
		self.assertFalse(open_items, open_items)
		self.assertFalse(frappe.db.exists("Error Log", {"method": ["like", "%reconciliation skipped%"]}))

	# 14: reports and dashboard reconcile
	def test_reports_and_dashboard_reconcile(self):
		c1 = make_cheque(amount=111)
		c2 = make_cheque("Issued", amount=222, bank_account=self.accs.bank_account)
		from fibersoft_pdc_management.pdc.dashboard import get_dashboard_data
		data = get_dashboard_data({"company": COMPANY, "from_date": add_days(nowdate(), -1), "to_date": add_days(nowdate(), 1)})
		db_recv = flt(frappe.db.sql("""select sum(base_cheque_amount) from `tabPost Dated Cheque` where company=%s and docstatus=1
			and transaction_type='Received' and posting_date between %s and %s""", (COMPANY, add_days(nowdate(), -1), add_days(nowdate(), 1)))[0][0])
		self.assertEqual(flt(data["kpis"]["received"]["amount"]), db_recv)
		self.assertTrue(data["charts"])
		from frappe.desk.query_report import run
		for report in frappe.get_all("Report", {"module": "Post Dated Cheques Management", "report_type": "Script Report"}, pluck="name"):
			res = run(report, filters={"company": COMPANY, "from_date": add_days(nowdate(), -30), "to_date": add_days(nowdate(), 90)})
			self.assertIn("result", res, report)
		res = run("PDC Consolidated Register", filters={"company": COMPANY, "from_date": add_days(nowdate(), -1), "to_date": add_days(nowdate(), 1)})
		names = {r.get("name") for r in res["result"] if isinstance(r, dict)}
		self.assertIn(c1.name, names)
		self.assertIn(c2.name, names)

	# 15: permissions
	def test_action_permissions(self):
		from fibersoft_pdc_management.pdc.utils import check_action
		user = "pdc_readonly@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc({"doctype": "User", "email": user, "first_name": "RO", "send_welcome_email": 0,
				"roles": [{"role": "PDC Read Only"}]}).insert(ignore_permissions=True)
		c = make_cheque(amount=100)
		frappe.set_user(user)
		self.assertRaises(frappe.PermissionError, check_action, "Deposit")
		self.assertTrue(frappe.has_permission("Post Dated Cheque", "read"))
		self.assertFalse(frappe.has_permission("Post Dated Cheque", "create"))
		frappe.set_user("Administrator")

	# 16: multi-company separation
	def test_multi_company_separation(self):
		c = make_cheque(amount=100)
		other = frappe.db.get_value("Company", {"name": ["!=", COMPANY]}, "name")
		if not other:
			return
		d = frappe.get_doc({"doctype": "Cheque Deposit", "company": other, "deposit_date": nowdate(),
			"bank_account": self.accs.bank_account, "cheques": [{"cheque": c.name}]})
		self.assertRaises(frappe.ValidationError, d.insert)
		from fibersoft_pdc_management.pdc.dashboard import get_dashboard_data
		data = get_dashboard_data({"company": other, "from_date": add_days(nowdate(), -1), "to_date": add_days(nowdate(), 1)})
		self.assertEqual(flt(data["kpis"]["received"]["count"]), frappe.db.count("Post Dated Cheque",
			{"company": other, "docstatus": 1, "transaction_type": "Received", "posting_date": ["between", [add_days(nowdate(), -1), add_days(nowdate(), 1)]]}))

	def test_notifications_no_duplicates(self):
		from fibersoft_pdc_management.pdc import notifications
		c = make_cheque(amount=100, cheque_date=nowdate(), maturity_date=nowdate())
		notifications.send_maturity_reminders()
		notifications.send_maturity_reminders()
		self.assertEqual(frappe.db.count("PDC Reminder Log", {"cheque": c.name}), 1)
