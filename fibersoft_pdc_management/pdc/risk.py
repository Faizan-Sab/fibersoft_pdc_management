"""Party risk monitoring (dishonours, overdue cheques, exposure, concentration)."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from fibersoft_pdc_management.pdc.utils import get_settings


def party_risk_flags(summary, total_open_all=None):
	s = get_settings()
	flags = []
	if cint(s.risk_dishonour_count) and cint(summary.get("dishonoured_count")) >= cint(s.risk_dishonour_count):
		flags.append({"level": "high", "label": _("Multiple dishonoured cheques ({0})").format(summary.get("dishonoured_count"))})
	if cint(s.risk_overdue_count) and cint(summary.get("overdue_count")) >= cint(s.risk_overdue_count):
		flags.append({"level": "medium", "label": _("Frequent overdue cheques ({0})").format(summary.get("overdue_count"))})
	if flt(s.risk_exposure_amount) and flt(summary.get("open_amount")) >= flt(s.risk_exposure_amount):
		flags.append({"level": "medium", "label": _("High outstanding PDC exposure")})
	if total_open_all and flt(s.risk_concentration_percent):
		share = flt(summary.get("open_amount")) / total_open_all * 100
		if share >= flt(s.risk_concentration_percent):
			flags.append({"level": "medium", "label": _("Excessive concentration ({0}% of open PDCs)").format(flt(share, 1))})
	return flags
