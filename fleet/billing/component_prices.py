"""Resolve Fleet component defaults with ERPNext's selling price engine."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from erpnext.accounts.doctype.pricing_rule.pricing_rule import get_pricing_rule_for_item
from erpnext.stock.get_item_details import get_item_price


def get_selling_price(customer, item, date, company=None):
    customer = frappe.get_doc("Customer", customer) if isinstance(customer, str) else customer
    item = frappe.get_cached_doc("Item", item)
    company = company or customer.get("custom_billing_company") or frappe.defaults.get_global_default("company")
    currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
    if not currency:
        frappe.throw(_("Set a billing company with a default currency before pricing components."))
    price_list = _selling_price_list(customer, item.item_group, company)
    if price_list:
        currency = frappe.get_cached_value("Price List", price_list, "currency")
    args = frappe._dict(
        doctype="Sales Invoice Item", parenttype="Sales Invoice", name=None, parent=None,
        transaction_type="selling", company=company, customer=customer.name if not customer.is_new() else None,
        customer_group=customer.get("customer_group"), territory=customer.get("territory"),
        item_code=item.name, item_group=item.item_group, brand=item.get("brand"),
        qty=1, stock_qty=1, conversion_factor=1, uom=item.get("stock_uom") or "Nos",
        currency=currency, price_list=price_list, transaction_date=getdate(date),
        price_list_rate=0, conversion_rate=1, plc_conversion_rate=1,
    )
    prices = get_item_price(args, item.name) if price_list else []
    base_rate = flt(prices[0].price_list_rate) if prices else 0
    args.price_list_rate = base_rate
    invoice = frappe.get_doc({
        "doctype": "Sales Invoice", "company": company, "customer": args.customer,
        "currency": currency, "posting_date": args.transaction_date,
        "selling_price_list": price_list,
        "items": [{"item_code": item.name, "item_group": item.item_group,
                   "qty": 1, "stock_qty": 1, "uom": args.uom, "conversion_factor": 1,
                   "price_list_rate": base_rate, "rate": base_rate, "amount": base_rate}],
    })
    result = get_pricing_rule_for_item(args, doc=invoice)
    if not prices and not result.get("has_pricing_rule_for_rate"):
        return frappe._dict(rate=0, currency=currency, price_list=price_list)
    rate = flt(result.get("price_list_rate", base_rate))
    if result.get("margin_type") == "Percentage":
        rate *= 1 + flt(result.get("margin_rate_or_amount")) / 100
    elif result.get("margin_type") == "Amount":
        rate += flt(result.get("margin_rate_or_amount"))
    rate -= flt(result.get("discount_amount"))
    return frappe._dict(rate=rate, currency=currency, price_list=price_list)


def get_group_price(customer, item_group, date):
    item = frappe.db.get_value("Item", {"item_group": item_group, "disabled": 0}, "name")
    if item:
        return get_selling_price(customer, item, date)
    customer = frappe.get_doc("Customer", customer) if isinstance(customer, str) else customer
    company = customer.get("custom_billing_company") or frappe.defaults.get_global_default("company")
    currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
    return frappe._dict(rate=0, currency=currency, price_list=None)


def update_customer_defaults(customer):
    before = customer.get_doc_before_save()
    previous = {row.name: row for row in before.get("custom_customer_component_price", [])} if before else {}
    for row in customer.get("custom_customer_component_price", []):
        old = previous.get(row.name)
        if old and row.use_selling_price and (
            flt(old.customer_price) != flt(row.customer_price) or old.price_currency != row.price_currency
        ) and not customer.flags.get("refresh_selling_prices"):
            row.use_selling_price = 0
        price = get_group_price(customer, row.item_group, row.effective_from or getdate()) if row.item_group else None
        row.default_price = price.rate if price else 0
        row.default_price_currency = price.currency if price else None
        row.item_type = row.item_group
        if row.use_selling_price and price:
            row.customer_price = price.rate
            row.price_currency = price.currency


def refresh_customer_prices(customer):
    """Refresh stored defaults on invoice generation without changing agreed rates."""
    customer.flags.refresh_selling_prices = True
    update_customer_defaults(customer)
    for row in customer.get("custom_customer_component_price", []):
        frappe.db.set_value("Customer Component Price", row.name, {
            "default_price": row.default_price, "default_price_currency": row.default_price_currency,
            "customer_price": row.customer_price, "price_currency": row.price_currency,
        }, update_modified=False)


def _selling_price_list(customer, item_group, company):
    group_list = frappe.db.get_value("Item Default", {
        "parent": item_group, "parenttype": "Item Group", "company": company,
    }, "default_price_list")
    defaults = frappe.db.get_single_value("Selling Settings", "selling_price_list")
    for name in (customer.get("default_price_list"), group_list, defaults):
        if name:
            details = frappe.db.get_value("Price List", name, ["selling", "enabled"], as_dict=True)
            if details and details.selling and details.enabled:
                return name
    return None
