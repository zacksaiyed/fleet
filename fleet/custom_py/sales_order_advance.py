"""Preview advance charges on a proforma and preserve them on its invoice."""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_last_day, getdate

from fleet.custom_py.advance_period import advance_end_date
from fleet.custom_py.billing import (
    _collect_all_billing_items, _get_item_installation_date, _get_subscription_intervals,
    is_item_billed_in_other_submitted_invoice,
)
from fleet.custom_py.sales_order import (
    _customer_component_rate, _current_sales_order, installation_in_sales_order, installation_billing_month,
)


@frappe.whitelist(methods=["POST"])
def get_customer_advance_defaults(customer: str) -> dict:
    frappe.has_permission("Sales Order", "create", throw=True)
    frappe.get_doc("Customer", customer).check_permission("read")
    vehicles = frappe.get_list("Vehicle", filters={"custom_customer": customer},
                               fields=["name", "custom_branch", "custom_last_billed_upto_date"],
                               limit_page_length=0)
    if not vehicles:
        return {"start_date": None, "vehicles": []}
    gps_items = frappe.get_all("Item", filters={"item_group": "GPS Device"}, pluck="name")
    if not gps_items:
        return {"start_date": None, "vehicles": []}
    rows = frappe.get_all("Vehicle Item", filters={
        "parenttype": "Vehicle", "parentfield": "custom_vehicle_item",
        "parent": ["in", [v.name for v in vehicles]], "status": "Installed",
    }, fields=["parent", "item", "date_of_installation", "date", "creation"])
    gps_items = set(gps_items)
    dates = {}
    for row in rows:
        if not row.item or row.item.strip() not in gps_items:
            continue
        installed = row.date_of_installation or row.date or row.creation
        if installed:
            dates[row.parent] = min(dates.get(row.parent, getdate(installed)), getdate(installed))
    return {
        "start_date": str(min(dates.values()).replace(day=1)) if dates else None,
        "vehicles": [{"vehicle": v.name, "customer": customer, "branch": v.custom_branch,
                      "last_billed_upto_date": v.custom_last_billed_upto_date}
                     for v in vehicles if v.name in dates],
    }


@frappe.whitelist(methods=["POST"])
def get_advance_start_date(customer: str, vehicles: str) -> str:
    frappe.has_permission("Sales Order", "create", throw=True)
    frappe.get_doc("Customer", customer).check_permission("read")
    dates = []
    for vehicle in _selected_vehicle_docs(customer, vehicles).values():
        for row in vehicle.get("custom_vehicle_item", []):
            installed = row.get("date_of_installation")
            if not installed and row.status == "Installed":
                installed = row.get("date") or row.creation
            if row.item and installed:
                dates.append(getdate(installed))
    if not dates:
        frappe.throw(_("Set an installation date on the selected vehicles before getting advance charges."))
    return str(min(dates))


@frappe.whitelist(methods=["POST"])
def get_advance_items(customer: str, company: str, currency: str, transaction_date: str,
                      vehicles: str, from_date: str, months: int, sales_order: str | None = None) -> list[dict]:
    frappe.has_permission("Sales Order", "create", throw=True)
    customer_doc = frappe.get_doc("Customer", customer)
    customer_doc.check_permission("read")
    company_doc = frappe.get_doc("Company", company)
    company_doc.check_permission("read")
    current_order = _current_sales_order(sales_order, customer, company)
    if currency not in ("USD", company_doc.default_currency):
        frappe.throw(_("Select USD or the company currency before getting vehicles."))
    start = getdate(from_date)
    end = advance_end_date(start, months)
    vehicle_docs = _selected_vehicle_docs(customer, vehicles)
    customer_doc.custom_billing_currency = "USD" if currency == "USD" else "LOCAL"
    billing_months = []
    month = start.replace(day=1)
    while month <= end:
        billing_months.append({"year": month.year, "month": month.month, "label": month.strftime("%B %Y")})
        month = getdate(add_months(month, 1))
    exchange = flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local"))
    rows = _collect_all_billing_items(
        list(vehicle_docs.values()), vehicle_docs, {customer: customer_doc}, customer_doc, None,
        billing_months, start, end, True, True, False, exchange, company, include_accessories=False,
    )
    items = []
    key = pricing_key(customer, company, currency, start, months)
    for entry in rows:
        row = entry["invoice_item"]
        if not row.get("custom_is_installation") and not row.get("custom_is_subscription"):
            continue
        item = frappe.get_doc("Item", row["item_code"])
        item.check_permission("read")
        if item.disabled or not item.is_sales_item:
            continue
        if row.get("custom_is_installation"):
            if installation_in_sales_order(row["custom_vehicle"], item.name, current_order):
                continue
            rate = _customer_component_rate(customer_doc, item, company, currency, getdate(transaction_date), exchange)
            row.update(rate=rate, custom_original_rate=rate, custom_final_rate=rate)
            row.update(installation_billing_month(vehicle_docs[row["custom_vehicle"]], item.name))
        else:
            if row.get("custom_billing_decision") == "Chargeable" and not row.get("custom_waived"):
                row["custom_final_rate"] = flt(row["custom_original_rate"])
            row["rate"] = row["custom_final_rate"]
            month = getdate(row["custom_billing_month"])
            vehicle = vehicle_docs[row["custom_vehicle"]]
            installed = _get_item_installation_date(vehicle.name, vehicle, item.name, month)
            row["custom_service_from"] = max(start, month, installed)
            row["custom_service_to"] = min(end, get_last_day(month))
        row["custom_advance_pricing_key"] = key
        items.append(row)
    return items


def _selected_vehicle_docs(customer, vehicles):
    names = frappe.parse_json(vehicles)
    if not isinstance(names, list) or not names or any(not isinstance(v, str) or not v for v in names):
        frappe.throw(_("Select valid vehicles."))
    docs = {}
    for name in dict.fromkeys(names):
        vehicle = frappe.get_doc("Vehicle", name)
        vehicle.check_permission("read")
        if vehicle.custom_customer != customer:
            frappe.throw(_("Vehicle {0} does not belong to the selected Customer.").format(name))
        docs[name] = vehicle
    return docs


def pricing_key(customer, company, currency, start, months):
    values = [customer, company, currency, str(getdate(start)), cint(months)]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def validate_order(doc, method=None):
    if not doc.get("custom_is_advance_payment"):
        if any(row.get("custom_advance_pricing_key") for row in doc.items):
            frappe.throw(_("Remove advance charge rows before disabling Advance Billing."))
        return
    end = advance_end_date(doc.custom_billing_start_date, doc.custom_advance_months)
    doc.custom_billing_end_date = end
    key = pricing_key(doc.customer, doc.company, doc.currency, doc.custom_billing_start_date, doc.custom_advance_months)
    vehicles = set()
    seen = set()
    for row in doc.items:
        if not (row.get("custom_is_installation") or row.get("custom_is_subscription")):
            continue
        if row.get("custom_advance_pricing_key") != key:
            frappe.throw(_("Advance period or order details changed. Remove the charge rows and get vehicles again."))
        if row.get("custom_billing_month"):
            row.custom_billing_month_label = getdate(row.custom_billing_month).strftime("%B %Y")
        identity = (row.custom_vehicle, row.item_code, cint(row.get("custom_is_installation")),
                    str(row.get("custom_billing_month") or ""))
        if identity in seen or flt(row.qty) != 1:
            frappe.throw(_("Use one charge row per vehicle, item and billing month with Quantity 1."))
        seen.add(identity)
        vehicles.add(row.custom_vehicle)
    if not vehicles:
        frappe.throw(_("Get vehicle charges before saving an advance Sales Order."))
    doc.set("custom_advance_vehicle_details", [
        {"vehicle": name, "customer": doc.customer, "advance_months": cint(doc.custom_advance_months)}
        for name in sorted(vehicles)
    ])
    if doc.docstatus == 0 or getattr(doc, "_action", None) == "submit":
        from fleet.custom_py.sales_order_payments import apply_customer_subscription_rates

        apply_customer_subscription_rates(doc)
        for row in doc.items:
            if row.get("custom_is_installation") and row.get("custom_final_rate") is not None:
                row.price_list_rate = flt(row.get("custom_original_rate"))
                row.rate = 0 if row.get("custom_waived") else flt(row.custom_final_rate)
            if row.get("custom_is_installation") or row.get("custom_is_subscription"):
                row.discount_percentage = 0
                row.discount_amount = 0
        doc.calculate_taxes_and_totals()


def prepare_invoice(doc, method=None):
    orders = {row.get("sales_order") for row in doc.items if row.get("sales_order")}
    advances = [frappe.get_doc("Sales Order", name) for name in orders
                if frappe.db.get_value("Sales Order", name, "custom_is_advance_payment")]
    if not advances:
        return
    if not doc.get("custom_is_advance_payment"):
        from fleet.custom_py.sales_order_payments import validate_monthly_order_links

        validate_monthly_order_links(doc, advances)
        return
    if len(orders) != 1 or len(advances) != 1:
        frappe.throw(_("Create an advance invoice from one Sales Order at a time."))
    order = advances[0]
    order.check_permission("read")
    if order.docstatus != 1:
        frappe.throw(_("Submit the advance Sales Order before making its invoice."))
    if doc.customer != order.customer or doc.company != order.company or doc.currency != order.currency:
        frappe.throw(_("Advance invoice Customer, Company and Currency must match its Sales Order."))
    expected = {row.name: row for row in order.items}
    if {row.get("so_detail") for row in doc.items} != set(expected) or len(doc.items) != len(expected):
        frappe.throw(_("Invoice all advance Sales Order rows together."))
    for row in doc.items:
        source = expected[row.so_detail]
        if flt(row.qty) != flt(source.qty) or (not row.get("custom_is_subscription") and flt(row.rate) != flt(source.rate)):
            frappe.throw(_("Advance invoice quantities and rates must match its Sales Order."))
        for field in ("custom_vehicle", "custom_is_installation", "custom_is_subscription",
                      "custom_billing_month", "custom_billing_month_label", "custom_custom_biling_month",
                      "custom_service_from", "custom_service_to",
                      "custom_original_rate", "custom_final_rate", "custom_billing_decision",
                      "custom_waived", "custom_waiver_reason", "custom_advance_pricing_key"):
            if row.get("custom_is_subscription") and field in (
                "custom_original_rate", "custom_final_rate", "custom_billing_decision", "custom_waived", "custom_waiver_reason"
            ):
                continue
            row.set(field, source.get(field))
    doc.custom_is_advance_payment = 1
    doc.custom_advance_months = order.custom_advance_months
    doc.custom_billing_start_date = order.custom_billing_start_date
    doc.custom_billing_end_date = order.custom_billing_end_date
    doc.custom_partial_invoice = 1
    doc.set("custom_advance_vehicle_details", [
        {"vehicle": row.vehicle, "customer": row.customer, "advance_months": row.advance_months}
        for row in order.custom_advance_vehicle_details
    ])


def check_invoice_overlap(doc, method=None):
    if not doc.get("custom_is_advance_payment"):
        return
    names = sorted({row.custom_vehicle for row in doc.items if row.get("custom_vehicle")})
    for name in names:
        # Serialize submissions for the same vehicle before inspecting other invoices.
        frappe.db.get_value("Vehicle", name, "name", for_update=True)
    for row in doc.items:
        if (not row.get("custom_vehicle") or row.get("custom_waived")
                or row.get("custom_billing_decision") in ("Waived", "Non Chargeable", "Under Warranty")):
            continue
        if row.get("custom_accessory_serial_no"):
            continue
        if row.get("custom_is_installation") and is_item_billed_in_other_submitted_invoice(
            row.custom_vehicle, row.item_code, exclude_invoice_name=doc.name, include_drafts=True,
        ):
            frappe.throw(_("Installation for {0} on {1} is already invoiced.").format(row.item_code, row.custom_vehicle))
        if not row.get("custom_is_subscription"):
            continue
        vehicle = frappe.get_doc("Vehicle", row.custom_vehicle)
        intervals = _get_subscription_intervals(vehicle, include_drafts=True, exclude_invoice=doc.name)
        start = getdate(row.get("custom_service_from") or doc.custom_billing_start_date)
        end = getdate(row.get("custom_service_to") or doc.custom_billing_end_date)
        if row.get("custom_billing_month"):
            month = getdate(row.custom_billing_month)
            start, end = max(start, month), min(end, get_last_day(month))
        if any(a <= end and b >= start for a, b in intervals.get(row.item_code.strip(), [])):
            frappe.throw(_("Subscription for {0} on {1} overlaps an existing invoice.").format(row.item_code, row.custom_vehicle))
