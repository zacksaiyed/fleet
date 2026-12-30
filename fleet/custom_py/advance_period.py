"""Anniversary month periods shared by advance orders and invoices."""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, getdate


def advance_end_date(start_date, months):
    if not start_date or cint(months) < 1 or cint(months) > 12:
        frappe.throw(_("Set a start date and Advance Months between 1 and 12."))
    return getdate(add_days(add_months(getdate(start_date), cint(months)), -1))


def advance_month_count(start_date, end_date):
    start, end = getdate(start_date), getdate(end_date)
    if end < start:
        frappe.throw(_("To Date cannot be before From Date."))
    months = (end.year - start.year) * 12 + end.month - start.month
    if getdate(add_days(add_months(start, months), -1)) < end:
        months += 1
    return max(1, months)
