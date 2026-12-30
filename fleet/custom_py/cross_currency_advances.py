"""Apply paid order advances across invoice currencies through one receivable account."""

import frappe
from frappe import _
from frappe.utils import flt


def get_order_names(doc):
    return sorted({row.get("sales_order") or row.get("custom_advance_sales_order")
                   for row in doc.get("items", [])
                   if row.get("sales_order") or row.get("custom_advance_sales_order")})


def has_cross_currency_orders(doc):
    return any(row.get("custom_advance_sales_order") for row in doc.get("items", []))


def convert_order_rate(rate, order, invoice):
    if order.currency == invoice.currency:
        return flt(rate)
    if flt(order.conversion_rate) <= 0 or flt(invoice.conversion_rate) <= 0:
        frappe.throw(_("Valid Sales Order and Sales Invoice conversion rates are required to apply the advance."))
    return flt(rate) * flt(order.conversion_rate) / flt(invoice.conversion_rate)


def prepare_cross_currency_advances(doc, method=None):
    submitting = getattr(doc, "_action", None) == "submit"
    if (doc.docstatus != 0 and not submitting) or doc.get("is_return") or doc.get("is_pos") or not has_cross_currency_orders(doc):
        return
    validate_cross_currency_links(doc)
    select_advance_account(doc)
    from fleet.custom_py.sales_order_payments import allocate_generated_order_advances

    allocate_generated_order_advances(doc)


def validate_cross_currency_links(doc):
    from fleet.custom_py.sales_order_payments import order_row_matches

    seen = set()
    for row in doc.items:
        if not row.get("custom_advance_sales_order"):
            continue
        order = frappe.get_doc("Sales Order", row.custom_advance_sales_order)
        order.check_permission("read")
        if (row.get("sales_order") or row.get("so_detail") or order.docstatus != 1
                or order.customer != doc.customer or order.company != doc.company or order.currency == doc.currency):
            frappe.throw(_("Cross-currency advances require a submitted Sales Order for the same Customer and Company."))
        source = next((source for source in order.items if source.name == row.get("custom_advance_so_detail")), None)
        if not source or source.name in seen or not order_row_matches(row, source, match_rate=False):
            frappe.throw(_("Advance order items must match the invoice item, vehicle, period and quantity."))
        seen.add(source.name)
        if not row.get("custom_is_subscription") and flt(row.rate, 6) != flt(convert_order_rate(source.rate, order, doc), 6):
            frappe.throw(_("Installation rates must match the converted Sales Order rate."))
        filters = {"custom_advance_so_detail": source.name, "docstatus": ["<", 2]}
        if doc.name:
            filters["parent"] = ["!=", doc.name]
        if frappe.db.exists("Sales Invoice Item", filters):
            frappe.throw(_("This Sales Order item is already linked to another active invoice."))


def select_advance_account(doc):
    if not has_cross_currency_orders(doc):
        return
    references = frappe.get_all("Payment Entry Reference", filters={
        "reference_doctype": "Sales Order", "reference_name": ["in", get_order_names(doc)],
        "docstatus": 1, "allocated_amount": [">", 0]}, pluck="parent")
    accounts = frappe.get_all("Payment Entry", filters={
        "name": ["in", references], "docstatus": 1, "company": doc.company,
        "party_type": "Customer", "party": doc.customer, "payment_type": "Receive"}, pluck="paid_from") if references else []
    accounts = {account for account in accounts if account}
    if len(accounts) > 1:
        frappe.throw(_("Matching order advances use multiple receivable accounts. Reconcile them before creating this invoice."))
    if not accounts:
        return
    account = frappe.get_cached_value("Account", next(iter(accounts)),
        ["name", "company", "account_currency", "account_type", "disabled", "is_group"], as_dict=True)
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    if (not account or account.company != doc.company or account.disabled or account.is_group
            or account.account_type != "Receivable" or account.account_currency not in (doc.currency, company_currency)):
        frappe.throw(_("The order advance requires a compatible active receivable account."))
    if account.account_currency != doc.currency and not frappe.db.get_single_value(
        "Accounts Settings", "allow_multi_currency_invoices_against_single_party_account"
    ):
        frappe.throw(_("Enable multi-currency invoices against a single party account to apply this order advance."))
    doc.debit_to = account.name
    doc.party_account_currency = account.account_currency


def set_cross_currency_advances(doc):
    from erpnext.controllers.accounts_controller import get_advance_journal_entries, get_advance_payment_entries

    orders = get_order_names(doc)
    entries = get_advance_journal_entries("Customer", doc.customer, [doc.debit_to],
        "credit_in_account_currency", "Sales Order", orders, include_unallocated=False)
    entries += get_advance_payment_entries("Customer", doc.customer, [doc.debit_to],
        "Sales Order", orders, include_unallocated=False)
    total = ((doc.base_rounded_total or doc.base_grand_total) if doc.party_account_currency == doc.company_currency
             else (doc.rounded_total or doc.grand_total))
    remaining = max(flt(total), 0)
    for entry in entries:
        amount = min(max(flt(entry.amount), 0), remaining)
        if amount <= 0:
            continue
        doc.append("advances", {"reference_type": entry.reference_type,
            "reference_name": entry.reference_name, "reference_row": entry.reference_row,
            "remarks": entry.remarks, "advance_amount": flt(entry.amount), "allocated_amount": amount,
            "ref_exchange_rate": flt(entry.exchange_rate), "account": doc.debit_to,
            "difference_posting_date": doc.posting_date})
        remaining -= amount
