import frappe
from frappe.desk.query_report import get_filtered_data, get_report_doc
from frappe.utils import flt, nowdate

from erpnext.accounts.report.accounts_receivable.accounts_receivable import ReceivablePayableReport


def get_customer_account_summary(invoice_name: str) -> dict | None:
	if frappe.session.user == "Guest" or not frappe.db.exists("Sales Invoice", invoice_name):
		return None

	invoice = frappe.get_doc("Sales Invoice", invoice_name)
	if not invoice.has_permission("read"):
		return None

	try:
		get_report_doc("Accounts Receivable Summary")
		frappe.get_doc("Company", invoice.company).check_permission("read")
		frappe.get_doc("Customer", invoice.customer).check_permission("read")
	except frappe.PermissionError:
		return None

	report = ReceivablePayableReport({
		"company": invoice.company,
		"party_type": "Customer",
		"party": [invoice.customer],
		"report_date": nowdate(),
		"ageing_based_on": "Due Date",
		"in_party_currency": 0,
	})
	report.run({"account_type": "Receivable", "naming_by": ["Selling Settings", "cust_master_name"]})
	# Use the same outstanding voucher rows displayed by Accounts Receivable.
	rows = get_filtered_data(
		"Sales Invoice", report.columns, report.data, frappe.session.user
	)
	totals = {
		field: sum(flt(row.get(field)) for row in rows)
		for field in ("invoiced", "paid", "credit_note", "outstanding")
	}
	invoice_doctypes = frappe.get_hooks("invoice_doctypes")
	totals["advance"] = sum(
		max(flt(row.paid) - flt(row.invoiced), 0)
		for row in rows
		if row.voucher_type not in invoice_doctypes
	)
	totals["paid"] -= totals["advance"]
	totals["currency"] = report.company_currency
	return add_credit_adjustments(totals)


def add_credit_adjustments(totals: dict) -> dict:
	"""Combine posted report advances and credits without adding draft documents."""
	totals["adjustment"] = flt(totals.get("advance")) + flt(totals.get("credit_note"))
	return totals
