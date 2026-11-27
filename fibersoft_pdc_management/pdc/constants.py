"""Lifecycle constants for Post Dated Cheques."""

RECEIVED = "Received"
ISSUED = "Issued"

METHOD_MEMO = "Memo-only PDC tracking"
METHOD_CLEARING = "PDC clearing account method"
METHOD_ADVANCED = "Advanced accounting workflow"

# Statuses in which a cheque is still "live" (not finally resolved)
OPEN_STATUSES = (
	"Received", "In Custody", "Deposited", "Submitted for Clearance",
	"Issued", "Delivered", "Presented", "Expired",
)
# Statuses where the cheque is still physically with us / not yet handed to the bank or payee bank
PRE_BANK_RECEIVED = ("Received", "In Custody")
PRE_BANK_ISSUED = ("Issued", "Delivered")
IN_BANK = ("Deposited", "Submitted for Clearance", "Presented")
FINAL_SUCCESS = ("Realized", "Cleared")
TERMINAL = ("Realized", "Cleared", "Returned", "Replaced", "Cancelled")

# Overdue = maturity passed and nothing done with it yet
OVERDUE_STATUSES = ("Received", "In Custody", "Expired", "Issued", "Delivered")

# Allowed status transitions per transaction type.  Key = current status.
TRANSITIONS = {
	RECEIVED: {
		"Draft": ("Approved", "Received", "Cancelled"),
		"Approved": ("Draft", "Received", "Cancelled"),
		"Received": ("In Custody", "Deposited", "Returned", "Replaced", "Expired", "Cancelled"),
		"In Custody": ("In Custody", "Deposited", "Returned", "Replaced", "Expired", "Cancelled"),
		"Deposited": ("Submitted for Clearance", "Realized", "Dishonoured", "Received", "In Custody"),
		"Submitted for Clearance": ("Realized", "Dishonoured", "Deposited", "Received", "In Custody"),
		"Realized": ("Dishonoured", "Deposited", "Submitted for Clearance"),
		"Dishonoured": ("Replaced", "Returned", "Deposited", "Submitted for Clearance", "Realized"),
		"Expired": ("Returned", "Replaced", "Cancelled", "Received", "In Custody"),
		"Returned": ("Received", "In Custody", "Dishonoured", "Expired"),
		"Replaced": ("Received", "In Custody", "Dishonoured", "Expired"),
		"Cancelled": (),
	},
	ISSUED: {
		"Draft": ("Approved", "Issued", "Cancelled"),
		"Approved": ("Draft", "Issued", "Cancelled"),
		"Issued": ("Delivered", "Presented", "Cleared", "Dishonoured", "Returned", "Replaced", "Expired", "Cancelled"),
		"Delivered": ("Delivered", "Presented", "Cleared", "Dishonoured", "Returned", "Replaced", "Expired", "Cancelled"),
		"Presented": ("Cleared", "Dishonoured", "Issued", "Delivered"),
		"Cleared": ("Presented", "Issued", "Delivered"),
		"Dishonoured": ("Replaced", "Returned", "Presented", "Issued", "Delivered"),
		"Expired": ("Returned", "Replaced", "Cancelled", "Issued", "Delivered"),
		"Returned": ("Issued", "Delivered", "Dishonoured", "Expired"),
		"Replaced": ("Issued", "Delivered", "Dishonoured", "Expired"),
		"Cancelled": (),
	},
}

DEPOSITABLE = ("Received", "In Custody", "Dishonoured")
CLEARABLE = {RECEIVED: ("Deposited", "Submitted for Clearance"), ISSUED: ("Issued", "Delivered", "Presented")}
DISHONOURABLE = {RECEIVED: ("Deposited", "Submitted for Clearance", "Realized"), ISSUED: ("Issued", "Delivered", "Presented")}
RETURNABLE = {RECEIVED: ("Received", "In Custody", "Dishonoured", "Expired"), ISSUED: ("Issued", "Delivered", "Dishonoured", "Expired")}
REPLACEABLE = {RECEIVED: ("Received", "In Custody", "Dishonoured", "Expired"), ISSUED: ("Issued", "Delivered", "Dishonoured", "Expired")}
CANCELLABLE = ("Received", "In Custody", "Issued", "Delivered", "Expired")

# Journal Entry events produced by the engine.  These hold the cheque value in the ledger
# and are mirrored on dishonour / return / replacement.
POSITION_EVENTS = ("Receipt", "Issue", "Deposit", "Presentation", "Clearance")

STATUS_COLORS = {
	"Draft": "red", "Approved": "purple", "Received": "blue", "In Custody": "cyan", "Issued": "blue",
	"Delivered": "cyan", "Deposited": "orange", "Submitted for Clearance": "yellow", "Presented": "yellow",
	"Cleared": "green", "Realized": "green", "Dishonoured": "red", "Returned": "grey", "Replaced": "purple",
	"Cancelled": "grey", "Expired": "pink",
}

ACTIONS = ("Approve", "Custody Transfer", "Delivery", "Deposit", "Clear", "Dishonour", "Return", "Replace", "Cancel")
DEFAULT_ACTION_ROLES = {
	"Approve": ("PDC Approver", "PDC Manager", "Accounts Manager"),
	"Custody Transfer": ("PDC User", "PDC Officer", "PDC Manager", "Accounts Manager"),
	"Delivery": ("PDC User", "PDC Officer", "PDC Manager", "Accounts Manager"),
	"Deposit": ("PDC Officer", "PDC Manager", "Accounts Manager"),
	"Clear": ("PDC Officer", "PDC Manager", "Accounts Manager"),
	"Dishonour": ("PDC Officer", "PDC Manager", "Accounts Manager"),
	"Return": ("PDC Officer", "PDC Manager", "Accounts Manager"),
	"Replace": ("PDC Officer", "PDC Manager", "Accounts Manager"),
	"Cancel": ("PDC Manager", "Accounts Manager"),
}
PDC_ROLES = ("PDC User", "PDC Data Entry", "PDC Officer", "PDC Manager", "PDC Approver", "PDC Auditor", "PDC Read Only")
