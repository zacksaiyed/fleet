"""Customer vehicle installation charges for proforma Sales Orders."""

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, getdate

from fleet.custom_py.billing import is_item_billed_in_other_submitted_invoice
from fleet.custom_py.item_type_billing import is_item_charge_enabled


@frappe.whitelist(methods=["POST"])
def get_vehicle_installation_items(
    customer: str, company: str, currency: str, transaction_date: str, vehicles: str,
    sales_order: str | None = None,
) -> list[dict]:
    """Return unbilled installation items owned by the selected Customer."""
    frappe.has_permission("Sales Order", "create", throw=True)
    customer_doc = frappe.get_doc("Customer", customer)
    customer_doc.check_permission("read")
    company_doc = frappe.get_doc("Company", company)
    company_doc.check_permission("read")
    current_order = _current_sales_order(sales_order, customer, company)
    if currency not in ("USD", company_doc.default_currency):
        frappe.throw(_("Select USD or the company currency before getting vehicles."))
    vehicles = frappe.parse_json(vehicles)
    if not isinstance(vehicles, list) or any(not isinstance(name, str) or not name for name in vehicles):
        frappe.throw(_("Select valid vehicles."))
    if not vehicles:
        frappe.throw(_("Select at least one vehicle."))

    date = getdate(transaction_date)
    exchange_rate = flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local"))
    items = []
    for name in dict.fromkeys(vehicles):
        vehicle = frappe.get_doc("Vehicle", name)
        vehicle.check_permission("read")
        if vehicle.custom_customer != customer:
            frappe.throw(_("Vehicle {0} does not belong to the selected Customer.").format(name))
        items.extend(_installation_items(vehicle, customer_doc, company, currency, date, exchange_rate, current_order))
    return items


def _installation_items(vehicle, customer, company, currency, date, exchange_rate, current_order=None):
    items = []
    seen = set()
    for row in vehicle.get("custom_vehicle_item", []):
        if row.get("serial_no") or not row.item or row.item in seen or row.status != "Installed" or not cint(row.is_chargeable):
            continue
        installation_date = row.get("date_of_installation") or row.get("date")
        if not installation_date or getdate(installation_date) > date:
            continue
        if not is_item_charge_enabled(row.item, "installation"):
            continue
        if is_item_billed_in_other_submitted_invoice(vehicle.name, row.item, include_drafts=True):
            continue
        if installation_in_sales_order(vehicle.name, row.item, current_order):
            continue
        item = frappe.get_doc("Item", row.item)
        item.check_permission("read")
        if item.disabled or not item.is_sales_item:
            continue
        rate = _customer_component_rate(customer, item, company, currency, date, exchange_rate)
        items.append({
            "item_code": item.name, "qty": 1, "rate": rate,
            "custom_vehicle": vehicle.name, "custom_is_installation": 1,
            "custom_registration_number": vehicle.get("custom_cleaned_licence_plate_number") or vehicle.name,
            "custom_cleaned_licence_plate_number": vehicle.get("custom_cleaned_licence_plate_number") or vehicle.name,
            "custom_is_subscription": 0, "custom_is_component": 1,
            "custom_included": 1, "custom_waived": 0,
            "custom_billing_decision": "Chargeable", "custom_rate_code": "",
            "custom_original_rate": rate, "custom_final_rate": rate,
            **installation_billing_month(vehicle, item.name),
            "description": _("Installation Charge - {0} - {1}").format(escape_html(vehicle.name), escape_html(item.item_name or item.name)),
        })
        seen.add(row.item)
    return items


def validate_vehicle_customer(doc, method=None):
    """Keep installation rows tied to the Sales Order Customer after edits."""
    vehicles = {row.get("custom_vehicle") for row in doc.items if row.get("custom_is_installation") or row.get("custom_is_subscription")}
    for vehicle in vehicles:
        if not vehicle or frappe.db.get_value("Vehicle", vehicle, "custom_customer") != doc.customer:
            frappe.throw(_("Installation vehicles must belong to the Sales Order Customer."))
    for row in doc.items:
        if row.get("custom_is_installation"):
            row.update(installation_billing_month(frappe.get_doc("Vehicle", row.custom_vehicle), row.item_code))


def installation_billing_month(vehicle, item_code):
    rows = [row for row in vehicle.get("custom_vehicle_item", [])
            if row.item and row.item.strip() == item_code.strip()]
    rows.sort(key=lambda row: row.status != "Installed")
    for row in rows:
        installed = row.get("date_of_installation") or (row.get("date") if row.status == "Installed" else None)
        if installed:
            month = getdate(installed).replace(day=1)
            return {"custom_billing_month": str(month), "custom_custom_biling_month": month.month,
                    "custom_billing_month_label": month.strftime("%B %Y")}
    return {}


def validate_installation_charges(doc, method=None):
    if doc.docstatus == 2:
        return
    rows = [row for row in doc.items if row.get("custom_is_installation")]
    for vehicle in sorted({row.custom_vehicle for row in rows if row.get("custom_vehicle")}):
        frappe.db.get_value("Vehicle", vehicle, "name", for_update=True)
    seen = set()
    for row in rows:
        key = (row.get("custom_vehicle"), row.item_code)
        if key in seen or flt(row.qty) != 1:
            frappe.throw(_("Use one installation charge with Quantity 1 per vehicle and item."))
        seen.add(key)
        if installation_in_sales_order(*key, current_order=doc.name, for_update=True):
            frappe.throw(_("Installation charge for {0} on vehicle {1} already exists in another Sales Order.").format(
                row.item_code, row.custom_vehicle
            ))


def installation_in_sales_order(vehicle, item_code, current_order=None, for_update=False):
    order = frappe.qb.DocType("Sales Order")
    item = frappe.qb.DocType("Sales Order Item")
    query = (
        frappe.qb.from_(order).join(item).on(item.parent == order.name)
        .select(item.name)
        .where((order.docstatus < 2) & (item.parenttype == "Sales Order")
               & (item.custom_vehicle == vehicle) & (item.item_code == item_code)
               & (item.custom_is_installation == 1))
        .limit(1)
    )
    if current_order:
        query = query.where(order.name != current_order)
    if for_update:
        query = query.for_update()
    return bool(query.run())


def _current_sales_order(name, customer, company):
    if not name:
        return None
    order = frappe.get_doc("Sales Order", name)
    order.check_permission("write")
    if order.docstatus != 0 or order.customer != customer or order.company != company:
        frappe.throw(_("Select the current draft Sales Order for this Customer and Company."))
    return order.name


def _customer_component_rate(customer, item, company, currency, date, exchange_rate):
    """Use this Customer's Item Group price effective on the Sales Order date."""
    prices = sorted(
        (row for row in customer.get("custom_customer_component_price", [])
         if row.item_group == item.item_group
         and (not row.effective_from or getdate(row.effective_from) <= date)
         and (not row.effective_to or getdate(row.effective_to) >= date)),
        key=lambda row: (getdate(row.effective_from or "1900-01-01"), -cint(row.idx)),
        reverse=True,
    )
    if not prices:
        frappe.throw(_("Set a Customer Component Price for Item Group {0} on Customer {1}, effective on {2}.").format(
            item.item_group, customer.name, date
        ))
    price = prices[0]
    rate = flt(price.customer_price)
    price_currency = price.price_currency
    if not rate:
        rate = flt(price.default_price)
        price_currency = price.default_price_currency
        if not rate:
            from fleet.billing.component_prices import get_selling_price

            default = get_selling_price(customer, item.name, date, company=company)
            rate, price_currency = flt(default.rate), default.currency
    if not rate:
        return 0.0
    if not price_currency:
        frappe.throw(_("Set the price currency for Item Group {0} on Customer {1}.").format(
            item.item_group, customer.name
        ))
    if price_currency == currency:
        return rate
    local_currency = frappe.get_cached_value("Company", company, "default_currency")
    if {price_currency, currency} != {"USD", local_currency}:
        frappe.throw(_("Cannot convert Customer Component Price from {0} to {1}.").format(
            price_currency, currency
        ))
    if exchange_rate <= 0:
        frappe.throw(_("Set a valid USD to local exchange rate in Fleet Billing Settings."))
    return rate * exchange_rate if price_currency == "USD" else rate / exchange_rate
