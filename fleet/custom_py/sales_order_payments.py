"""Apply order-linked advances through ERPNext's invoice allocation flow."""


def enable_order_advance_allocation(doc, method=None):
    if doc.docstatus == 2 or doc.get("is_return") or doc.get("is_pos"):
        return
    from fleet.custom_py.cross_currency_advances import get_order_names, has_cross_currency_orders

    if not get_order_names(doc):
        return

    doc.allocate_advances_automatically = 0 if has_cross_currency_orders(doc) else 1
    doc.only_include_allocated_payments = 1


def allocate_generated_order_advances(doc):
    import frappe
    from fleet.custom_py.cross_currency_advances import (
        get_order_names, has_cross_currency_orders, select_advance_account, set_cross_currency_advances,
    )

    if not get_order_names(doc):
        return
    enable_order_advance_allocation(doc)
    cross_currency = has_cross_currency_orders(doc)
    if (not doc.get("allocate_advances_automatically") and not cross_currency) or doc.get("is_return") or doc.get("is_pos"):
        return
    select_advance_account(doc)
    account_currency = frappe.get_cached_value("Account", doc.debit_to, "account_currency") if doc.debit_to else None
    if account_currency:
        doc.party_account_currency = account_currency
    doc.set("advances", [])
    doc.calculate_taxes_and_totals()
    if cross_currency:
        set_cross_currency_advances(doc)
    else:
        doc.set_advances()
    doc.calculate_taxes_and_totals()


def apply_customer_subscription_rates(doc, method=None):
    from frappe.utils import flt
    from fleet.custom_py.billing import get_customer_subscription_price

    submitting_order = doc.doctype == "Sales Order" and getattr(doc, "_action", None) == "submit"
    if (doc.docstatus != 0 and not submitting_order) or doc.get("is_return") or doc.get("is_pos"):
        return
    for row in doc.get("items", []):
        if not row.get("custom_is_subscription") or row.get("custom_is_installation"):
            continue
        code = row.get("custom_rate_code")
        if code not in ("LOCAL0", "LOCAL1", "USD0", "USD1"):
            continue
        original = flt(row.get("custom_original_rate"))
        final = row.get("custom_final_rate")
        ratio = flt(final) / original if original > 0 and final is not None else 1
        rate = get_customer_subscription_price(doc, row, code)
        decision = row.get("custom_billing_decision")
        waived = decision in ("Waived", "Non Chargeable", "Under Warranty") or (
            row.get("custom_waived") and decision != "Chargeable")
        row.custom_original_rate = rate
        row.custom_final_rate = 0 if waived else flt(rate * ratio, row.precision("rate"))
        row.price_list_rate = rate
        row.rate = row.custom_final_rate
        row.amount = flt(row.qty) * row.rate


def link_generated_invoice_orders(doc):
    """Find exact uninvoiced order rows backed by received order advances."""
    import frappe
    from frappe import _

    orders = frappe.get_list("Sales Order", filters={
        "customer": doc.customer, "company": doc.company,
        "docstatus": 1, "advance_paid": [">", 0], "status": ["not in", ["Closed", "On Hold"]],
    }, pluck="name", limit_page_length=0)
    sources = []
    for name in sorted(orders):
        frappe.db.get_value("Sales Order", name, "name", for_update=True)
        order = frappe.get_doc("Sales Order", name)
        sources.extend((order, row) for row in order.items)
    if not sources:
        return
    used = set(frappe.get_all("Sales Invoice Item", filters={
        "so_detail": ["in", [row.name for _, row in sources]], "docstatus": ["<", 2],
    }, pluck="so_detail"))
    used.update(frappe.get_all("Sales Invoice Item", filters={
        "custom_advance_so_detail": ["in", [row.name for _, row in sources]], "docstatus": ["<", 2],
    }, pluck="custom_advance_so_detail"))
    for row in doc.items:
        if row.get("custom_accessory_serial_no") or row.get("sales_order") or row.get("custom_advance_sales_order") or not row.get("custom_vehicle"):
            continue
        candidates = [(order, source) for order, source in sources
                      if source.name not in used and order_row_matches(row, source, match_rate=False)]
        if len(candidates) > 1:
            frappe.throw(_("Multiple paid Sales Orders match item {0} for vehicle {1}. "
                           "Create this invoice from the intended Sales Order.").format(row.item_code, row.custom_vehicle))
        if candidates:
            order, source = candidates[0]
            from fleet.custom_py.cross_currency_advances import convert_order_rate

            if order.currency == doc.currency:
                row.sales_order = order.name
                row.so_detail = source.name
            else:
                row.custom_advance_sales_order = order.name
                row.custom_advance_so_detail = source.name
            if row.get("custom_is_subscription"):
                row.rate = row.get("custom_final_rate") if row.get("custom_final_rate") is not None else row.rate
            else:
                row.rate = convert_order_rate(source.rate, order, doc)
                row.custom_final_rate = row.rate
                row.custom_original_rate = convert_order_rate(source.get("custom_original_rate") or source.rate, order, doc)
                for field in ("custom_billing_decision", "custom_waived", "custom_waiver_reason", "custom_rate_code"):
                    row.set(field, source.get(field))
            row.amount = row.qty * row.rate
            used.add(source.name)


def order_row_matches(row, source, match_rate=True):
    from frappe.utils import cint, flt, getdate

    for field in ("item_code", "custom_vehicle"):
        if row.get(field) != source.get(field):
            return False
    for field in ("custom_is_installation", "custom_is_subscription"):
        if cint(row.get(field)) != cint(source.get(field)):
            return False
    if not (row.get("custom_is_installation") or row.get("custom_is_subscription")):
        return False
    for field in (("qty", "rate") if match_rate else ("qty",)):
        if flt(row.get(field), 6) != flt(source.get(field), 6):
            return False
    # Match dated charges, never a label such as "July" across different years.
    month, source_month = row.get("custom_billing_month"), source.get("custom_billing_month")
    if not month or not source_month or getdate(month) != getdate(source_month):
        return False
    if row.get("custom_is_subscription"):
        for field in ("custom_service_from", "custom_service_to"):
            date, source_date = row.get(field), source.get(field)
            if not date or not source_date or getdate(date) != getdate(source_date):
                return False
    return True


def validate_monthly_order_links(doc, orders):
    """Allow monthly billing against an advance order without copying its whole period."""
    import frappe
    from frappe import _

    for order in orders:
        order.check_permission("read")
        if (order.docstatus != 1 or order.customer != doc.customer
                or order.company != doc.company or order.currency != doc.currency):
            frappe.throw(_("Invoice Customer, Company and Currency must match a submitted Sales Order."))
        sources = {row.name: row for row in order.items}
        for row in doc.items:
            if row.get("sales_order") != order.name:
                continue
            source = sources.get(row.get("so_detail"))
            if not source or not order_row_matches(row, source, match_rate=not row.get("custom_is_subscription")):
                frappe.throw(_("Monthly invoice charges must match their Sales Order item, vehicle, period and quantity; installation rates must also match."))
