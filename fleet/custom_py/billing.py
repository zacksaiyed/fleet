from fleet.api.error_handling import handle_api_errors

from fleet.custom_py.advance_coverage import (
    advance_waiver_reason,
    covered_days,
    get_annual_advance_coverage,
    uncovered_periods,
    waive_installation,
)

import re
from datetime import date
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, add_months, cint, flt, get_last_day, getdate, nowdate, today
import calendar
import json
from typing import Any, Dict, List, Optional, Tuple, Union, Set
from fleet.custom_py.customer_custom import BLACK_COMPANY, WHITE_COMPANY
from fleet.custom_py import accessory_billing
from fleet.custom_py.accessory_units import SERIES
from fleet.custom_py.item_type_billing import is_item_charge_enabled, is_type_charge_enabled

@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def is_vehicle_item_chargeable(vehicle: str | Document | dict, item_code: str) -> bool:
    """
    Check whether a specific item on a vehicle is marked as chargeable (`is_chargeable` == 1).
    Only chargeable items are included during invoice creation.

    Args:
        vehicle (str | Document | dict): Vehicle name, dict, or Frappe Document.
        item_code (str): Item code to check.

    Returns:
        bool: True if the item on the vehicle has is_chargeable enabled (1/True), False otherwise.
    """
    if not vehicle or not item_code:
        return False

    item_code = str(item_code).strip()

    if isinstance(vehicle, str):
        val = frappe.db.get_value(
            "Vehicle Item",
            filters={
                "parent": vehicle.strip(),
                "item": item_code,
                "is_chargeable": 1,
            },
            fieldname="is_chargeable",
        )
        return bool(cint(val))

    vehicle_items = vehicle.get("custom_vehicle_item") or []
    for row in vehicle_items:
        r_item = getattr(row, "item", None) if not isinstance(row, dict) else row.get("item")
        if r_item and str(r_item).strip() == item_code:
            is_chg = getattr(row, "is_chargeable", None) if not isinstance(row, dict) else row.get("is_chargeable")
            if cint(is_chg) == 1:
                return True

    return False


@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def is_vehicle_item_billed(vehicle: str | Document | dict, item_code: str) -> bool:
    """
    Check whether a specific item on a vehicle is marked as billed (`billed` == 1).

    Args:
        vehicle (str | Document | dict): Vehicle name, dict, or Frappe Document.
        item_code (str): Item code to check.

    Returns:
        bool: True if the item on the vehicle has billed enabled (1/True), False otherwise.
    """
    if not vehicle or not item_code:
        return False

    item_code = str(item_code).strip()

    if isinstance(vehicle, str):
        val = frappe.db.get_value(
            "Vehicle Item",
            filters={
                "parent": vehicle.strip(),
                "item": item_code,
                "billed": 1,
            },
            fieldname="billed",
        )
        return bool(cint(val))

    vehicle_items = vehicle.get("custom_vehicle_item") or []
    for row in vehicle_items:
        r_item = getattr(row, "item", None) if not isinstance(row, dict) else row.get("item")
        if r_item and str(r_item).strip() == item_code:
            is_bld = getattr(row, "billed", None) if not isinstance(row, dict) else row.get("billed")
            if cint(is_bld) == 1:
                return True

    return False


@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def is_vehicle_item_eligible_for_invoice(vehicle: str | Document | dict, item_code: str, billing_date: str | date | None = None) -> bool:
    """
    Determines if a vehicle item should be added to an invoice:
    - Item must be chargeable (`is_chargeable` == 1).
    - If vehicle has `custom_last_billed_upto_date` >= billing_date (already invoiced for that period)
      and item is marked as billed (`billed` == 1), it must NOT be included.
    - If item has `billed` == 0 and `is_chargeable` == 1, it is eligible for invoicing.
    """
    if not is_vehicle_item_chargeable(vehicle, item_code):
        return False

    if billing_date:
        v_last_billed = None
        if isinstance(vehicle, str):
            v_last_billed = frappe.db.get_value("Vehicle", vehicle, "custom_last_billed_upto_date")
        elif hasattr(vehicle, "get"):
            v_last_billed = vehicle.get("custom_last_billed_upto_date")

        if v_last_billed and getdate(v_last_billed) >= getdate(billing_date):
            if is_vehicle_item_billed(vehicle, item_code):
                item_type = frappe.db.get_value("Item", item_code, "custom_item_type")
                if not is_type_charge_enabled(item_type, "subscription"):
                    return False
                vehicle_doc = frappe.get_doc("Vehicle", vehicle) if isinstance(vehicle, str) else vehicle
                rows = vehicle_doc.get("custom_vehicle_item", [])
                return not any(
                    row.item == item_code and cint(row.get("subscription_billed")) for row in rows
                )

    return True
def get_chargeable_vehicle_items(vehicle) -> set:
    """
    Retrieve all chargeable item codes for a given vehicle.

    Args:
        vehicle (str | Document | dict): Vehicle name, dict, or Frappe Document.

    Returns:
        set: Set of item codes where `is_chargeable` is enabled.
    """
    if not vehicle:
        return set()

    if isinstance(vehicle, str):
        rows = frappe.get_all(
            "Vehicle Item",
            filters={"parent": vehicle.strip(), "is_chargeable": 1},
            pluck="item",
        )
        return {str(r).strip() for r in rows if r}

    chargeable = set()
    for row in (vehicle.get("custom_vehicle_item") or []):
        r_item = getattr(row, "item", None) if not isinstance(row, dict) else row.get("item")
        is_chg = getattr(row, "is_chargeable", None) if not isinstance(row, dict) else row.get("is_chargeable")
        if r_item and cint(is_chg) == 1:
            chargeable.add(str(r_item).strip())

    return chargeable


@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def get_billing_data(docname: str | None = None):
    if not docname:
        return []

    invoice = frappe.get_doc("Sales Invoice", docname)
    invoice.check_permission("read")
    json_data = invoice.get("custom_fleet_data_json")

    if json_data:
        return json.loads(json_data)

    return []

@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def get_all_vehicles():
    return frappe.get_list("Vehicle", fields=["license_plate"], limit_page_length=0)

@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def get_vehicle_classification(vehicle_name: str, date: str | date):
    t_date = getdate(date)
    month_start = getdate(f"{t_date.year}-{t_date.month:02d}-01")

    # 1. Check if Vehicle Classification Log exists for this vehicle and month
    log_val = frappe.db.get_value(
        "Vehicle Classification Log",
        filters={"vehicle": vehicle_name, "month": month_start, "device_item": ["is", "not set"]},
        fieldname="classification_type"
    )
    if log_val:
        return "CB" if (log_val or "").upper() == "CB" else "LOCAL"

    # 2. Fallback to computing dynamically
    from fleet.custom_py.classification_scheduler import compute_vehicle_monthly_classification
    return compute_vehicle_monthly_classification(vehicle_name, date)


@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def get_customer_billing_currency(customer: Document):
    billing_currency = customer.custom_billing_currency
    if not billing_currency and customer.custom_parent_customer:
        billing_currency = frappe.db.get_value("Customer", customer.custom_parent_customer, "custom_billing_currency")
    return billing_currency or "USD"


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def get_subscription_rate(
    customer: str | Document, vehicle_classification: str, billing_currency: str,
    target_date: str | date, item_group: str | None = None,
):
    if isinstance(customer, str):
        customer = frappe.get_doc("Customer", customer)
    customer.check_permission("read")
    # Map rates according to specification:
    if billing_currency == "USD":
        if vehicle_classification == "CB":
            field_history = "usd_0"
            field_customer = "custom_usd_0"
            field_settings = "usd0"
        else:
            field_history = "usd_1"
            field_customer = "custom_usd_1"
            field_settings = "usd1"
    elif billing_currency == "LOCAL":
        if vehicle_classification == "CB":
            field_history = "local_0"
            field_customer = "custom_local0"
            field_settings = "local0"
        else:
            field_history = "local_1"
            field_customer = "custom_local1"
            field_settings = "local1"
    else: # BOTH mode
        if vehicle_classification == "CB":
            field_history = "usd_0"
            field_customer = "custom_usd_0"
            field_settings = "usd0"
        else:
            field_history = "local_1"
            field_customer = "custom_local1"
            field_settings = "local1"

    billing_date = getdate(target_date)
    rate_records = frappe.get_all(
        "Billing Subscription Rate",
        filters={"customer": customer.name, "item_group": ["is", "not set"],
                 "effective_from": ["<=", billing_date]},
        fields=["effective_to", field_history],
        order_by="effective_from desc, creation desc, name desc",
    )
    from fleet.custom_py.subscription_rates import get_default_group_rate, get_group_rate, has_default_group_rate

    rate = get_group_rate(customer, item_group, field_settings, billing_date)
    if rate is None and has_default_group_rate(item_group) and not any(
        row.item_group == item_group for row in customer.get("custom_subscription_rates", [])
    ):
        rate = 0.0
    if rate is None:
        for record in rate_records:
            if record.effective_to and getdate(record.effective_to) < billing_date:
                continue
            history_rate = flt(record.get(field_history))
            if history_rate:
                return history_rate, field_settings.upper()
            break
        rate = flt(customer.get(field_customer))
    if rate == 0.0:
        rate = get_default_group_rate(item_group, field_settings)

    if rate == 0.0 and field_settings in ("local0", "local1"):
        usd_rate, usd_code = get_subscription_rate(customer, vehicle_classification, "USD", target_date, item_group)
        if usd_rate:
            exchange_rate = flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local"))
            if exchange_rate <= 0:
                frappe.throw(_("Set a valid USD to local exchange rate in Fleet Billing Settings."))
            rate = usd_rate * exchange_rate

    return rate, field_settings.upper()


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def get_invoice_rate_code_price(invoice: str, item: str, rate_code: str) -> Dict[str, float]:
    if rate_code not in ("USD0", "USD1", "LOCAL0", "LOCAL1"):
        frappe.throw(_("Select a valid rate code."))
    doc = frappe.get_doc("Sales Invoice", invoice)
    doc.check_permission("write")
    if doc.docstatus != 0:
        frappe.throw(_("Rate codes can only be changed on a draft invoice."))
    row = next((entry for entry in doc.items if entry.name == item), None)
    if not row or not row.get("custom_is_subscription"):
        frappe.throw(_("Select a subscription item from this invoice."))
    return {"rate": get_customer_subscription_price(doc, row, rate_code)}


def get_customer_subscription_price(doc, row, rate_code):
    customer = frappe.get_doc("Customer", doc.customer)
    customer.check_permission("read")
    start = getdate(row.get("custom_billing_month") or doc.get("custom_billing_start_date") or doc.posting_date)
    month = cint(row.get("custom_custom_biling_month"))
    if month and not row.get("custom_billing_month"):
        year = start.year + int(month < start.month)
        start = getdate(f"{year}-{month:02d}-01")
    mode = "USD" if rate_code.startswith("USD") else "LOCAL"
    classification = "CB" if rate_code.endswith("0") else "Local"
    item_group = frappe.get_cached_value("Item", row.get("item_code"), "item_group") if row.get("item_code") else None
    rate = get_subscription_rate(customer, classification, mode, start, item_group)[0]
    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    source_currency = "USD" if mode == "USD" else company_currency
    if not company_currency or doc.currency not in ("USD", company_currency):
        frappe.throw(_("Cannot determine the currency conversion for this invoice."))
    if source_currency != doc.currency:
        exchange_rate = flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local"))
        if exchange_rate <= 0:
            frappe.throw(_("Set a valid USD to local exchange rate in Fleet Billing Settings."))
        rate = rate * exchange_rate if mode == "USD" else rate / exchange_rate
    return rate



@frappe.whitelist(methods=["POST"])
@handle_api_errors
def check_charge_subscription(
    customer: str | Document, vehicle_name: str, item_code: str,
    b_y: int, b_m: int, inst_y: int, inst_m: int, install_date: str | date,
):
    if not is_item_charge_enabled(item_code, "subscription"):
        return False, 0.0
    if isinstance(customer, str):
        customer = frappe.get_doc("Customer", customer)
    customer.check_permission("read")

    install_date = getdate(install_date)
    month_start = getdate(f"{b_y}-{b_m:02d}-01")
    from fleet.custom_py.sim_activity import get_sim_activity_dates

    from fleet.custom_py.device_sim import get_device_classification, get_device_group

    item_group = get_device_group(item_code)
    v_class = get_device_classification(vehicle_name, item_group, month_start)
    dates = get_sim_activity_dates(vehicle_name, month_start, customer.name, include_future=True,
                                   item_group=item_group, device_item=item_code)
    last_act_date = dates["CB" if v_class == "CB" else "Local"]
    charge_subscription, _ = _subscription_activity_decision(customer, install_date, month_start, last_act_date)

    rate = 0.0
    if charge_subscription:
        target_date = f"{b_y}-{str(b_m).zfill(2)}-01"
        month_end = add_days(add_months(getdate(target_date), 1), -1)
        v_class = get_device_classification(vehicle_name, item_group, month_end)
        billing_currency = get_customer_billing_currency(customer)
        item_group = frappe.get_cached_value("Item", item_code, "item_group")
        res_rate = get_subscription_rate(customer, v_class, billing_currency, target_date, item_group)
        rate = res_rate[0] if isinstance(res_rate, tuple) else res_rate

    return charge_subscription, rate


def _subscription_activity_decision(customer, install_date, month_start, last_activity_date):
    month_start = getdate(month_start)
    install_date = getdate(install_date)
    install_month = install_date.replace(day=1)
    if month_start < install_month:
        return False, "Installation is in a later month"
    if month_start == install_month:
        if install_date.day > cint(customer.custom_installation_cutoff_day or 15):
            return False, "Installation date after cutoff"
        return True, ""
    if not last_activity_date:
        return False, "No activity recorded"
    activity = getdate(last_activity_date)
    if activity < month_start:
        return False, "Last activity in prior month"
    if activity >= add_months(month_start, 1):
        return True, ""
    if activity.day <= cint(customer.custom_active_satus_cutoff_day or 15):
        return False, "Last activity before cutoff"
    return True, ""


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def generate_customer_invoice(
    customer_id: str,
    from_date: Optional[Union[str, Any]] = None,
    to_date: Optional[Union[str, Any]] = None,
    vehicles: Optional[Union[str, List[str]]] = None,
    is_partial: Union[bool, str, int] = False,
    is_advance: Union[bool, str, int] = False,
    waive_subscription: Union[bool, str, int] = False,
    company: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate sales invoices for a customer and its branches based on vehicle installations and subscriptions.
    """
    target_customer = frappe.get_doc("Customer", customer_id)
    target_customer.check_permission("read")
    frappe.has_permission("Sales Invoice", "create", throw=True)
    if company:
        frappe.has_permission("Company", "read", doc=company, throw=True)
        if not frappe.db.exists("Company", company):
            frappe.throw(_("Company {0} does not exist.").format(company))
    current_date = getdate()

    if from_date:
        from_date = getdate(from_date)
    if to_date:
        to_date = getdate(to_date)

    is_partial = True if (is_partial is True or is_partial in ["True", "1", 1]) else False
    is_advance = True if (is_advance is True or is_advance in ["True", "1", 1]) else False
    waive_subscription = is_advance and (
        waive_subscription is True or waive_subscription in ["True", "1", 1]
    )

    if from_date and to_date and cint(target_customer.get("custom_ignore_billing_cycle")) and not is_advance:
        parent_frequency = frappe.db.get_value(
            "Customer", target_customer.custom_parent_customer, "custom_invoice_frequency_months"
        ) if target_customer.custom_parent_customer else None
        frequency = max(1, cint(parent_frequency or target_customer.custom_invoice_frequency_months or 1))
        cycles = _split_invoice_cycles(from_date, to_date, frequency)
        if len(cycles) > 1:
            invoices = []
            for start, end in cycles:
                result = generate_customer_invoice(
                    customer_id=customer_id, from_date=start, to_date=end, vehicles=vehicles,
                    is_partial=is_partial, company=company,
                )
                if result.get("status") == "error":
                    frappe.throw(result.get("message"))
                invoices.extend(result.get("invoices", []))
            return {"status": "success", "invoices": invoices,
                    "message": _("Invoices generated: {0}").format(", ".join(invoices)) if invoices else _("No eligible charges in the selected cycles.")}

    customers_to_bill, customer_map, parent_customer_id, customer_modes = _resolve_customer_hierarchy(target_customer)

    linked_vehicles, vehicle_docs = _get_linked_vehicles(customer_map, vehicles)
    if not linked_vehicles:
        return {"status": "error", "message": f"No vehicles linked to customer {customer_id} or its children."}

    invoice_start_date, invoice_end_date, frequency_months, billing_months = _resolve_billing_dates(
        target_customer, from_date, to_date, linked_vehicles, vehicle_docs, current_date
    )

    if not from_date and not to_date and not is_advance:
        if invoice_start_date.day != 1 or invoice_end_date != get_last_day(invoice_end_date):
            is_partial = True

    usd_to_local = flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local") or 1.0)

    from fleet.billing.component_prices import refresh_customer_prices

    for customer_doc in customer_map.values():
        refresh_customer_prices(customer_doc)

    billing_items = _collect_all_billing_items(
        linked_vehicles=linked_vehicles,
        vehicle_docs=vehicle_docs,
        customer_map=customer_map,
        target_customer=target_customer,
        parent_customer_id=parent_customer_id,
        billing_months=billing_months,
        invoice_start_date=invoice_start_date,
        invoice_end_date=invoice_end_date,
        is_advance=is_advance,
        is_partial=is_partial,
        waive_subscription=waive_subscription,
        usd_to_local=usd_to_local,
        company=company if is_advance else None,
    )

    if not billing_items:
        if not from_date and not to_date and not is_advance:
            next_period = _next_activity_billing_cycle(
                linked_vehicles, invoice_end_date, target_customer
            )
            if next_period:
                return generate_customer_invoice(
                    customer_id=customer_id, from_date=next_period[0], to_date=next_period[1],
                    vehicles=vehicles, is_partial=is_partial, company=company,
                )
        return {"status": "info", "message": _("No eligible items found for this period; existing invoices may already cover it.")}

    grouped_invoices = _group_billing_items(billing_items, customer_modes)
    company_name, company_currency = _resolve_billing_company(target_customer)
    if company:
        company_name = company
        company_currency = frappe.db.get_value("Company", company, "default_currency")

    created_invoices = []
    for key, group in grouped_invoices.items():
        inv_name = _create_sales_invoice_from_group(
            group=group,
            customer_map=customer_map,
            company_name=company_name,
            company_currency=company_currency,
            invoice_start_date=invoice_start_date,
            invoice_end_date=invoice_end_date,
            current_date=current_date,
            is_partial=is_partial,
            usd_to_local=usd_to_local,
            company_override=bool(company),
        )
        if inv_name:
            created_invoices.append(inv_name)

    if not created_invoices:
        all_waived = all(
            all(i.get("custom_billing_decision") == "Waived" or i.get("custom_waived") == 1 for i in g["items"])
            for g in grouped_invoices.values()
        ) if grouped_invoices else False
        if all_waived:
            return {"status": "success", "message": "No invoices generated as all items in this period were waived."}
        return {"status": "info", "message": "No chargeable invoices generated for this period."}

    if len(created_invoices) > 1:
        from fleet.fleet.doctype.billing_audit_log.billing_audit_log import log_billing_event

        for invoice_name in created_invoices:
            log_billing_event(
                reference_doctype="Sales Invoice",
                reference_name=invoice_name,
                event_type="Transaction Split",
                new_value={
                    "customer": customer_id,
                    "split_group_invoices": created_invoices,
                    "total_split_count": len(created_invoices),
                },
                remarks=f"Billing run split into {len(created_invoices)} invoices.",
            )

    return {
        "status": "success",
        "message": f"Invoices generated successfully: {', '.join(created_invoices)}",
        "invoices": created_invoices,
    }


def _next_activity_billing_cycle(vehicles, previous_end, customer):
    vehicle_names = [row.name for row in vehicles]
    if not vehicle_names:
        return None
    activities = frappe.get_all(
        "Vehicle Activity Details", filters={"vehicle": ["in", vehicle_names],
                                             "last_activity_date": [">", previous_end]},
        fields=["last_activity_date"], order_by="last_activity_date asc", limit=1,
    )
    if not activities:
        return None
    parent_frequency = frappe.db.get_value(
        "Customer", customer.custom_parent_customer, "custom_invoice_frequency_months"
    ) if customer.get("custom_parent_customer") else None
    frequency = max(1, cint(parent_frequency or customer.custom_invoice_frequency_months or 1))
    start = getdate(add_days(previous_end, 1))
    return start, _calendar_cycle_end(start, frequency)


def _calendar_cycle_end(start, frequency):
    start = getdate(start)
    frequency = max(1, cint(frequency))
    end_month = min(((start.month - 1) // frequency + 1) * frequency, 12)
    return get_last_day(start.replace(month=end_month, day=1))


def _split_invoice_cycles(from_date, to_date, frequency):
    start, end = getdate(from_date), getdate(to_date)
    if start > end:
        frappe.throw(_("From Date must not be after To Date."))
    cycles = []
    while start <= end:
        cycle_end = min(_calendar_cycle_end(start, frequency), end)
        cycles.append((start, cycle_end))
        start = getdate(add_days(cycle_end, 1))
    return cycles


def _resolve_customer_hierarchy(target_customer: Any) -> Tuple[List[Any], Dict[str, Any], Optional[str], Dict[str, str]]:
    """
    Resolves customer hierarchy including child branch customers and invoice generation modes.
    """
    customers_to_bill = [target_customer]
    parent_customer_id = None
    if not target_customer.custom_parent_customer:
        parent_customer_id = target_customer.name
        children = frappe.get_all(
            "Customer",
            filters={"custom_parent_customer": target_customer.name},
            fields=["name"],
        )
        for child in children:
            customers_to_bill.append(frappe.get_doc("Customer", child.name))
    else:
        parent_customer_id = target_customer.custom_parent_customer

    customer_map = {c.name: c for c in customers_to_bill}

    customer_modes = {}
    for c in customers_to_bill:
        mode = c.custom_invoice_generation_mode
        if not mode and c.custom_parent_customer:
            mode = frappe.db.get_value("Customer", c.custom_parent_customer, "custom_invoice_generation_mode")
        if not mode:
            mode = "Per Customer"
        customer_modes[c.name] = mode

    return customers_to_bill, customer_map, parent_customer_id, customer_modes


def _get_linked_vehicles(
    customer_map: Dict[str, Any],
    vehicles: Optional[Union[str, List[str]]] = None,
) -> Tuple[List[Any], Dict[str, Any]]:
    """
    Retrieves linked vehicle records and loads their full documents into memory.
    """
    if vehicles:
        if isinstance(vehicles, str):
            vehicles = json.loads(vehicles)
        if not isinstance(vehicles, list):
            frappe.throw(_("Vehicles must be a list."))
        linked_vehicles = frappe.get_all(
            "Vehicle",
            filters={"name": ["in", vehicles], "custom_customer": ["in", list(customer_map)]},
            fields=["name", "license_plate", "custom_cleaned_licence_plate_number", "custom_customer", "custom_branch", "model"],
        )
        if {v.name for v in linked_vehicles} != set(vehicles):
            frappe.throw(_("Selected vehicles must belong to the customer or an eligible child customer."))
    else:
        all_customer_ids = list(customer_map.keys())
        linked_vehicles = frappe.get_all(
            "Vehicle",
            filters={"custom_customer": ["in", all_customer_ids]},
            fields=["name", "license_plate", "custom_cleaned_licence_plate_number", "custom_customer", "custom_branch", "model"],
        )

    vehicle_docs = {}
    for vehicle in linked_vehicles:
        vehicle_docs[vehicle.name] = frappe.get_doc("Vehicle", vehicle.name)

    return linked_vehicles, vehicle_docs


def _resolve_billing_dates(
    target_customer: Any,
    from_date: Optional[Any],
    to_date: Optional[Any],
    linked_vehicles: List[Any],
    vehicle_docs: Dict[str, Any],
    current_date: Any,
) -> Tuple[Any, Any, int, List[Dict[str, Any]]]:
    """
    Determines invoice start date, end date, frequency months, and billing months breakdown.
    """
    frequency_months = None
    if target_customer.custom_parent_customer:
        parent_freq = frappe.db.get_value("Customer", target_customer.custom_parent_customer, "custom_invoice_frequency_months")
        if parent_freq:
            frequency_months = cint(parent_freq)
    if not frequency_months and target_customer.custom_invoice_frequency_months:
        frequency_months = cint(target_customer.custom_invoice_frequency_months)
    if not frequency_months:
        frequency_months = 1

    last_billed_upto = None if cint(target_customer.get("custom_ignore_billing_cycle")) else target_customer.custom_last_billed_upto_date

    earliest_install_date = None
    earliest_unbilled_vehicle_date = None
    if not from_date or not to_date:
        for vehicle in linked_vehicles:
            doc = vehicle_docs[vehicle.name]
            for row in doc.get("custom_vehicle_item", []):
                if (
                    row.status == "Installed"
                    and row.item
                    and (row.get("date_of_installation") or row.date)
                    and is_vehicle_item_chargeable(doc, row.item)
                    and not cint(row.billed)
                ):
                    r_date = getdate(row.get("date_of_installation") or row.date)
                    if not earliest_install_date or r_date < earliest_install_date:
                        earliest_install_date = r_date
                    if not doc.get("custom_last_billed_upto_date") and (
                        not earliest_unbilled_vehicle_date or r_date < earliest_unbilled_vehicle_date
                    ):
                        earliest_unbilled_vehicle_date = r_date

    if not from_date and not to_date and not last_billed_upto:
        advance_starts = [
            getdate(coverage.start_date)
            for vehicle in linked_vehicles
            for coverage in get_annual_advance_coverage(vehicle_docs[vehicle.name])
        ]
        if advance_starts:
            advance_start = min(advance_starts)
            earliest_install_date = min(earliest_install_date, advance_start) if earliest_install_date else advance_start

    if from_date and to_date:
        invoice_start_date = from_date
        invoice_end_date = to_date
        start_y = invoice_start_date.year
        start_m = invoice_start_date.month
        end_y = invoice_end_date.year
        end_m = invoice_end_date.month
        frequency_months = (end_y - start_y) * 12 + (end_m - start_m) + 1
    else:
        if last_billed_upto:
            invoice_start_date = add_days(getdate(last_billed_upto), 1)
        elif earliest_install_date:
            invoice_start_date = earliest_install_date
        else:
            invoice_start_date = current_date
        if cint(target_customer.get("custom_ignore_billing_cycle")):
            invoice_end_date = _calendar_cycle_end(invoice_start_date, frequency_months)
        else:
            calendar_start = getdate(invoice_start_date).replace(day=1)
            if not last_billed_upto:
                invoice_start_date = calendar_start
            invoice_end_date = _calendar_cycle_end(calendar_start, frequency_months)
        if last_billed_upto and earliest_unbilled_vehicle_date:
            invoice_start_date = min(invoice_start_date, earliest_unbilled_vehicle_date)
            frequency_months = (
                (invoice_end_date.year - invoice_start_date.year) * 12
                + invoice_end_date.month - invoice_start_date.month + 1
            )

    frequency_months = (
        (invoice_end_date.year - invoice_start_date.year) * 12
        + invoice_end_date.month - invoice_start_date.month + 1
    )
    billing_months = []
    start_y = invoice_start_date.year
    start_m = invoice_start_date.month
    for i in range(frequency_months):
        m = start_m + i
        y = start_y
        while m > 12:
            m -= 12
            y += 1
        billing_months.append({"year": y, "month": m, "label": calendar.month_name[m]})

    return invoice_start_date, invoice_end_date, frequency_months, billing_months


def _resolve_branch_billing_customer(
    vehicle: Any,
    customer_map: Dict[str, Any],
    target_customer: Any,
    parent_customer_id: Optional[str],
) -> Tuple[Optional[str], Optional[Any], Optional[str]]:
    """
    Resolves the billing customer doc and TPIN for a vehicle, taking branch mapping into account.
    """
    v_customer_id = vehicle.custom_customer
    v_branch = vehicle.custom_branch

    billing_customer_id = v_customer_id
    if v_branch:
        branch_mapped = False
        for c_name, c_doc in customer_map.items():
            if c_doc.custom_parent_customer:
                child_branches = [row.branch for row in c_doc.get("branches", [])]
                if v_branch in child_branches:
                    billing_customer_id = c_name
                    branch_mapped = True
                    break
        if not branch_mapped:
            for c_name, c_doc in customer_map.items():
                if c_doc.custom_parent_customer:
                    if c_name == v_branch or c_doc.customer_name == v_branch:
                        billing_customer_id = c_name
                        break

    if parent_customer_id and billing_customer_id != target_customer.name:
        is_child = False
        if not target_customer.custom_parent_customer:
            parent_of_billing = frappe.db.get_value("Customer", billing_customer_id, "custom_parent_customer")
            if parent_of_billing == target_customer.name:
                is_child = True
        if not is_child:
            return None, None, None

    v_customer = customer_map.get(billing_customer_id)
    if not v_customer:
        return None, None, None

    tpin = None
    if v_branch:
        for row in v_customer.get("branches", []):
            if row.branch == v_branch and row.tpin:
                tpin = row.tpin
                break
        if not tpin:
            tpin = frappe.db.get_value("Customer Branch", v_branch, "tpin")
    if not tpin:
        tpin = v_customer.custom_tpin

    return billing_customer_id, v_customer, tpin


def _resolve_currency_and_group(billing_currency: str, v_class: str) -> Tuple[str, str, Optional[str]]:
    """
    Resolves invoice currency mode, invoice currency, and vehicle group based on customer currency and vehicle class.
    """
    if billing_currency == "BOTH":
        if v_class == "CB":
            return "USD", "USD", "CB"
        else:
            return "LOCAL", "LOCAL", "Local"
    elif billing_currency == "USD":
        return "USD", "USD", None
    else:
        return "LOCAL", "LOCAL", None


def _collect_month_candidate_items(
    vehicle_name: str,
    vehicle_doc: Any,
    original_customer_id: str,
    month_start: Any,
    month_end: Any,
    invoice_start_date: Any,
    is_advance: bool,
    classification: Optional[str] = None,
) -> Dict[str, Optional[Any]]:
    """
    Collects eligible items and their latest recorded SIM activity or removal date.
    """
    month_activities = frappe.db.get_all(
        "Vehicle Activity Details",
        filters={
            "vehicle": vehicle_name,
            "customer": original_customer_id,
            "last_activity_date": [">=", month_start],
        },
        fields=["item", "last_activity_date", "item.custom_item_type as item_type"],
        order_by="last_activity_date desc",
    )

    from fleet.custom_py.sim_activity import get_sim_activity_dates
    classification = classification or get_vehicle_classification(vehicle_name, month_start)
    selected_class = "CB" if classification == "CB" else "Local"
    latest_sim_activity = get_sim_activity_dates(
        vehicle_name, month_start, original_customer_id, include_future=True
    )[selected_class]
    if latest_sim_activity and getdate(latest_sim_activity) < getdate(month_start):
        latest_sim_activity = None
    items_in_month: Dict[str, Optional[Any]] = {}
    for act in month_activities:
        if is_vehicle_item_eligible_for_invoice(vehicle_doc, act.item, month_end):
            if act.item not in items_in_month:
                items_in_month[act.item] = act.last_activity_date

    for row in vehicle_doc.get("custom_vehicle_item", []):
        if (
            row.status == "Installed"
            and row.item and not row.get("serial_no")
            and is_vehicle_item_eligible_for_invoice(vehicle_doc, row.item, month_end)
        ):
            row_install_date = row.get("date_of_installation") or row.date
            if not row_install_date and is_advance:
                row_install_date = frappe.db.get_value(
                    "GPS Installation Status Log",
                    {
                        "vehicle": vehicle_name,
                        "item": row.item,
                        "event_type": "Installed",
                    },
                    "event_date",
                    order_by="event_date asc",
                )
            if not row_install_date:
                continue

            inst_date = getdate(row_install_date)
            if is_advance and inst_date <= month_end:
                items_in_month.setdefault(row.item, None)
            elif not is_advance and (
                (inst_date >= month_start and inst_date <= month_end)
                or (inst_date <= month_end and is_vehicle_item_eligible_for_invoice(vehicle_doc, row.item, month_end))
            ):
                if row.item not in items_in_month:
                    items_in_month[row.item] = (
                        latest_sim_activity
                        if is_item_charge_enabled(row.item, "subscription") else None
                    )

    from fleet.custom_py.device_sim import get_device_classification, get_device_group

    for code in items_in_month:
        if is_item_charge_enabled(code, "subscription"):
            group = get_device_group(code)
            kind = get_device_classification(vehicle_name, group, month_start)
            dates = get_sim_activity_dates(vehicle_name, month_start, original_customer_id,
                include_future=True, item_group=group, device_item=code)
            activity = dates["CB" if kind == "CB" else "Local"]
            items_in_month[code] = activity if activity and getdate(activity) >= getdate(month_start) else None

    return items_in_month


def _get_item_installation_date(vehicle_name: str, vehicle_doc: Any, item: str, month_start: Any) -> Any:
    """
    Finds earliest installation date of an item from GPS status logs or vehicle items.
    """
    first_install = frappe.db.get_all(
        "GPS Installation Status Log",
        filters={
            "vehicle": vehicle_name,
            "item": item,
            "event_type": "Installed",
        },
        fields=["event_date"],
        order_by="event_date asc, creation asc, name asc",
        limit=1,
    )
    if first_install:
        return getdate(first_install[0].event_date)

    row_dates = [
        getdate(r.get("date_of_installation") or r.date)
        for r in vehicle_doc.get("custom_vehicle_item", [])
        if r.item == item and (r.get("date_of_installation") or r.date)
    ]
    if row_dates:
        return row_dates[0]

    return month_start


def _resolve_item_removal_status(
    vehicle_doc: Any,
    vehicle_name: str,
    item: str,
    month_start: Any,
    month_end: Any,
) -> Tuple[bool, int, List[Any]]:
    """
    Determines if item was removed prior to month (should skip) or removed within month, and finds status log.
    """
    status_log = frappe.db.get_all(
        "GPS Installation Status Log",
        filters={
            "vehicle": vehicle_name,
            "item": item,
            "event_date": ["<=", month_end],
        },
        fields=["event_type", "event_date"],
        order_by="event_date desc, creation desc, name desc",
        limit=1,
    )

    is_removed_in_month = 0
    if status_log and status_log[0].event_type == "Removed":
        rem_date = getdate(status_log[0].event_date)
        if rem_date < month_start:
            return True, 0, status_log
        else:
            is_removed_in_month = 1
    else:
        for v_item_row in vehicle_doc.get("custom_vehicle_item", []):
            if v_item_row.item == item and getattr(v_item_row, "status", "") == "Removed" and v_item_row.date:
                rem_row_date = getdate(v_item_row.date)
                if rem_row_date < month_start:
                    is_removed_in_month = -1
                elif month_start <= rem_row_date <= month_end:
                    is_removed_in_month = 1
        if is_removed_in_month == -1:
            return True, 0, status_log

    if is_removed_in_month == 1:
        has_newer_active_item = False
        for v_row in vehicle_doc.get("custom_vehicle_item", []):
            if v_row.item != item and getattr(v_row, "status", "") == "Installed":
                has_newer_active_item = True
                break
        if has_newer_active_item:
            return True, 0, status_log

    item_is_removed_flag = 0
    all_removal_logs = frappe.db.get_all(
        "GPS Installation Status Log",
        filters={"vehicle": vehicle_name, "item": item, "event_type": "Removed"},
        fields=["event_date"],
        limit=1,
    )
    if all_removal_logs:
        if getdate(all_removal_logs[0].event_date) >= month_start:
            item_is_removed_flag = 1
    else:
        for v_item_row in vehicle_doc.get("custom_vehicle_item", []):
            if v_item_row.item == item and getattr(v_item_row, "status", "") == "Removed" and v_item_row.date:
                if getdate(v_item_row.date) >= month_start:
                    item_is_removed_flag = 1

    return False, item_is_removed_flag, status_log


def _configured_component_exchange_rate(from_currency: str, to_currency: str, date: Any) -> float:
    if from_currency == to_currency:
        return 1.0
    for source, target, inverse in [(from_currency, to_currency, False), (to_currency, from_currency, True)]:
        rows = frappe.get_all(
            "Currency Exchange",
            filters={"from_currency": source, "to_currency": target, "date": ["<=", getdate(date)]},
            fields=["exchange_rate"], order_by="date desc, creation desc", limit_page_length=1,
        )
        if rows and flt(rows[0].exchange_rate) > 0:
            value = flt(rows[0].exchange_rate)
            return 1 / value if inverse else value
    frappe.throw(_("Set a Currency Exchange rate from {0} to {1} on or before {2} before billing.").format(from_currency, to_currency, getdate(date)))


def _resolve_installation_rate(
    v_customer_id: str,
    v_customer: Any,
    vehicle: Any,
    item: str,
    install_date: Any,
    inv_currency: str,
    usd_to_local: float,
    company: Optional[str] = None,
    selling_item: str | None = None,
) -> float:
    """Resolve the customer price for the item's Item Group on its installation date."""
    item_group = frappe.db.get_value("Item", item, "item_group") if item else None
    if not item_group:
        return 0.0

    rate = 0.0
    price_currency = None
    found = False
    use_selling_price = False
    for customer_name in (v_customer_id, v_customer.custom_parent_customer):
        if not customer_name:
            continue
        for doctype, filters, rate_field, order_by in (
            ("Customer Component Price History", {"customer": customer_name, "item_group": item_group, "is_legacy_brand_rate": 0}, "rate", "effective_from desc, changed_on desc"),
            ("Customer Component Price", {"parent": customer_name, "item_group": item_group}, "customer_price", "effective_from desc, idx asc"),
        ):
            rows = frappe.db.get_all(
                doctype, filters=filters,
                fields=[rate_field, "price_currency", "effective_from", "effective_to", "use_selling_price"],
                order_by=order_by,
            )
            for row in rows:
                effective_from = row.get("effective_from")
                effective_to = row.get("effective_to")
                if (not effective_from or getdate(effective_from) <= install_date) and (
                    not effective_to or getdate(effective_to) >= install_date
                ):
                    rate = flt(row.get(rate_field))
                    price_currency = row.get("price_currency")
                    use_selling_price = bool(row.get("use_selling_price"))
                    found = True
                    break
            if found:
                break
        if found:
            break

    if found and not rate and not use_selling_price:
        defaults = frappe.get_all("Customer Component Price", filters={
            "parent": customer_name, "parenttype": "Customer", "item_group": item_group,
        }, fields=["default_price", "default_price_currency", "effective_from", "effective_to"],
            order_by="effective_from desc, idx asc")
        for default in defaults:
            if (not default.effective_from or getdate(default.effective_from) <= install_date) and (
                not default.effective_to or getdate(default.effective_to) >= install_date
            ):
                rate = flt(default.default_price)
                price_currency = default.default_price_currency
                break

    if not found or use_selling_price or not rate:
        from fleet.billing.component_prices import get_selling_price

        price = get_selling_price(v_customer, selling_item or item, install_date, company=company)
        rate = price.rate if price else 0
        price_currency = price.currency if price else None

    if not rate:
        return 0.0
    if not price_currency:
        frappe.throw(_("Set the price currency for customer component {0} before billing.").format(item))
    company = company or frappe.db.get_value("Customer", v_customer_id, "custom_billing_company") or frappe.defaults.get_global_default("company")
    local_currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
    invoice_currency = "USD" if inv_currency == "USD" else local_currency
    if not invoice_currency:
        frappe.throw(_("Cannot determine the currency conversion for customer component {0}.").format(item))
    if price_currency == "ZMW" and local_currency != "ZMW":
        return rate * _configured_component_exchange_rate("ZMW", invoice_currency, install_date)
    if price_currency not in ("USD", local_currency):
        frappe.throw(_("Unsupported component price currency {0} for Company {1}.").format(price_currency, company))
    if price_currency != invoice_currency and usd_to_local <= 0:
        frappe.throw(_("Set a valid USD to local exchange rate in Fleet Billing Settings."))
    if price_currency == "USD" and invoice_currency != "USD":
        rate *= usd_to_local
    elif price_currency != "USD" and invoice_currency == "USD":
        rate /= usd_to_local
    return rate



def _build_installation_invoice_item(
    item: str,
    rate: float,
    vehicle: Any,
    vehicle_doc: Any,
    target_date: str,
    b_m: int,
    b_month_label: str,
    v_class: str,
    item_is_removed_flag: int,
) -> Dict[str, Any]:
    """
    Builds the invoice item dictionary for an installation charge.
    """
    item_type = frappe.get_cached_value("Item", item, "custom_item_type")
    if (item_type or "").strip().casefold() == "sim":
        rate = 0.0
    return {
        "custom_billing_month": target_date,
        "custom_custom_biling_month": b_m,
        "item_code": item,
        "qty": 1,
        "custom_is_installation": 1,
        "custom_rate_code": "",
        "custom_is_removed": item_is_removed_flag,
        "custom_vehicle": vehicle.name,
        "custom_registration_number": vehicle_doc.get("custom_cleaned_licence_plate_number") or vehicle.name,
        "custom_billing_month_label": b_month_label,
        "custom_original_rate": rate,
        "custom_final_rate": rate,
        "custom_billing_decision": "Chargeable",
        "custom_included": 1,
        "custom_waived": 0,
        "custom_waiver_reason": "",
        "custom_vehicle_type": "CB" if v_class == "CB" else ("LOCAL" if v_class in ["Local", "LOCAL"] else ""),
        "custom_comment": "",
        "custom_last_activity_date": None,
        "description": f"Installation Charge ({b_month_label}) - {vehicle.name}",
    }


def _build_subscription_invoice_item(
    v_customer: Any,
    v_class: str,
    billing_currency: str,
    target_date: str,
    b_y: int,
    b_m: int,
    b_month_label: str,
    vehicle: Any,
    vehicle_doc: Any,
    item: str,
    install_date: Any,
    status_log: list,
    last_act_date: Any,
    item_is_removed_flag: int,
    is_partial: bool,
    is_advance: bool,
    waive_subscription: bool,
    v_last_billed: Any,
    month_start: Any,
    month_end: Any,
    invoice_start_date: Any,
    invoice_end_date: Any,
    advance_coverage: Optional[list] = None,
    company: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Builds the invoice item dictionary for a subscription charge or waiver.
    """
    itm_type = frappe.db.get_value("Item", item, "custom_item_type")
    if not is_type_charge_enabled(itm_type, "subscription"):
        return None

    period_start = max(month_start, install_date, invoice_start_date)
    period_end = min(month_end, invoice_end_date)
    annual_days = covered_days(advance_coverage or [], period_start, period_end)
    if period_start <= period_end and not annual_days:
        invoiced_intervals = _get_subscription_intervals(vehicle_doc, include_drafts=True, company=company)
        if _subscription_period_is_covered(
            invoiced_intervals.get(item.strip(), []), period_start, period_end
        ):
            return None
        if any(start <= period_end and end >= period_start for start, end in invoiced_intervals.get(item.strip(), [])):
            frappe.throw(_(
                "Subscription for item {0} on vehicle {1} partially overlaps an existing invoice "
                "between {2} and {3}. Review the existing invoice before billing the remaining period."
            ).format(item, vehicle.name, period_start, period_end))

    item_group = frappe.get_cached_value("Item", item, "item_group")
    orig_rate, rate_code = get_subscription_rate(v_customer, v_class, billing_currency, target_date, item_group)
    active_cutoff = cint(v_customer.custom_active_satus_cutoff_day or 15)

    inst_y = install_date.year
    inst_m = install_date.month
    is_onboarding_month = (b_y == inst_y and b_m == inst_m)
    charge_subscription = True
    waiver_reason = ""

    if annual_days and annual_days == (period_end - period_start).days + 1:
        charge_subscription = False
        final_rate = 0.0
        billing_decision = "Waived"
        waiver_reason = advance_waiver_reason(advance_coverage, period_start, period_end)
    elif waive_subscription:
        charge_subscription = False
        waiver_reason = "Advance invoice subscription waived"
        final_rate = 0.0
        billing_decision = "Waived"
    elif is_advance and is_onboarding_month and install_date.day > cint(v_customer.custom_installation_cutoff_day or 15):
        return None
    elif is_partial:
        if not is_advance:
            eligible, _reason = _subscription_activity_decision(v_customer, install_date, month_start, last_act_date)
            if not eligible:
                return None
        total_days_in_month = (month_end - month_start).days + 1
        start_billing_date = max(month_start, install_date, invoice_start_date)
        if is_advance and v_last_billed:
            start_billing_date = max(start_billing_date, add_days(getdate(v_last_billed), 1))

        removal_date = None
        if status_log and status_log[0].event_type == "Removed":
            r_dt = getdate(status_log[0].event_date)
            if month_start <= r_dt <= month_end:
                removal_date = r_dt
        if not removal_date:
            for v_item_row in vehicle_doc.get("custom_vehicle_item", []):
                if v_item_row.item == item and getattr(v_item_row, "status", "") == "Removed" and v_item_row.date:
                    r_dt = getdate(v_item_row.date)
                    if month_start <= r_dt <= month_end:
                        removal_date = r_dt
                        break

        end_billing_date = min(
            removal_date if removal_date else month_end,
            invoice_end_date,
        )
        period_start, period_end = start_billing_date, end_billing_date

        if start_billing_date > end_billing_date:
            charge_subscription = False
            waiver_reason = "Not active in this month"
            final_rate = 0.0
            billing_decision = "Waived"
        else:
            active_days = (end_billing_date - start_billing_date).days + 1
            final_rate = round(orig_rate * (float(active_days) / float(total_days_in_month)), 2)
            billing_decision = "Chargeable"
    else:
        charge_subscription, waiver_reason = _subscription_activity_decision(
            v_customer, install_date, month_start, last_act_date
        )

        if charge_subscription:
            final_rate = orig_rate
            billing_decision = "Chargeable"
        else:
            final_rate = 0.0
            billing_decision = "Waived"

    if annual_days:
        waiver_reason = advance_waiver_reason(advance_coverage, period_start, period_end)
        if final_rate > 0:
            daily_rate = orig_rate / ((month_end - month_start).days + 1)
            final_rate = round(max(0.0, final_rate - daily_rate * annual_days), 2)
            billing_decision = "Chargeable" if final_rate else "Waived"
    if not (charge_subscription or waive_subscription or annual_days):
        return None

    return {
        "custom_billing_month": target_date,
        "custom_custom_biling_month": b_m,
        "item_code": item,
        "qty": 1,
        "custom_is_subscription": 1,
        "custom_service_from": period_start,
        "custom_service_to": period_end,
        "custom_is_removed": item_is_removed_flag,
        "custom_vehicle": vehicle.name,
        "custom_registration_number": vehicle_doc.get("custom_cleaned_licence_plate_number") or vehicle.name,
        "custom_cleaned_licence_plate_number": vehicle_doc.get("custom_cleaned_licence_plate_number") or vehicle.name,
        "custom_billing_month_label": b_month_label,
        "custom_original_rate": orig_rate,
        "custom_final_rate": final_rate,
        "custom_rate_code": rate_code,
        "custom_billing_decision": billing_decision,
        "custom_included": 1,
        "custom_waived": 1 if waive_subscription or annual_days else 0,
        "custom_waiver_reason": waiver_reason,
        "custom_vehicle_type": "CB" if v_class == "CB" else ("LOCAL" if v_class in ["Local", "LOCAL"] else ""),
        "custom_comment": "",
        "custom_last_activity_date": last_act_date,
        "custom_active_status_cutoff_day": active_cutoff,
        "description": f"Subscription Charge ({b_month_label}) - Vehicle: {vehicle.name}",
    }


def _collect_all_billing_items(
    linked_vehicles: List[Any],
    vehicle_docs: Dict[str, Any],
    customer_map: Dict[str, Any],
    target_customer: Any,
    parent_customer_id: Optional[str],
    billing_months: List[Dict[str, Any]],
    invoice_start_date: Any,
    invoice_end_date: Any,
    is_advance: bool,
    is_partial: bool,
    waive_subscription: bool,
    usd_to_local: float,
    company: Optional[str] = None,
    include_accessories: bool = True,
) -> List[Dict[str, Any]]:
    """
    Iterates across vehicles, billing months, and items to assemble all billing candidate items.
    """
    billing_items = []

    for vehicle in linked_vehicles:
        vehicle_doc = vehicle_docs[vehicle.name]
        billing_customer_id, v_customer, tpin = _resolve_branch_billing_customer(
            vehicle, customer_map, target_customer, parent_customer_id
        )
        if not v_customer:
            continue

        original_customer_id = vehicle.custom_customer
        v_customer_id = billing_customer_id
        v_branch = vehicle.custom_branch
        billing_currency = get_customer_billing_currency(v_customer)
        advance_coverage = [] if is_advance else get_annual_advance_coverage(vehicle_doc)
        advance_installation_items = set()
        if advance_coverage:
            advance_installation_items = set(frappe.get_all(
                "Sales Invoice Item",
                filters={
                    "parent": ["in", [coverage.name for coverage in advance_coverage]],
                    "custom_vehicle": vehicle.name,
                    "custom_is_installation": 1,
                },
                pluck="item_code",
            ))

        pending_accessories = accessory_billing.pending_units(vehicle_doc, invoice_end_date) if include_accessories else []
        for b_month in billing_months:
            b_y = b_month["year"]
            b_m = b_month["month"]
            target_date = f"{b_y}-{str(b_m).zfill(2)}-01"

            month_start = getdate(target_date)
            month_end = add_days(add_months(month_start, 1), -1)

            # Process service events independently of GPS activity, advance coverage and SKU deduplication.
            for unit in pending_accessories[:]:
                install_date = getdate(unit.date_of_installation)
                if install_date > month_end:
                    continue
                pending_accessories.remove(unit)
                service = accessory_billing.service_for(unit.item_type)
                v_class = get_vehicle_classification(vehicle.name, month_end)
                mode, currency, group = _resolve_currency_and_group(billing_currency, v_class)
                rate = _resolve_installation_rate(
                    v_customer_id, v_customer, vehicle, unit.item, install_date, currency,
                    usd_to_local, company=company, selling_item=service,
                )
                if rate <= 0:
                    frappe.throw(_("Set an installation price for {0} before billing.").format(unit.item_type))
                line = _build_installation_invoice_item(
                    service, rate, vehicle, vehicle_doc, target_date, b_m, b_month["label"],
                    v_class, int(unit.status == "Removed"),
                )
                line.update(
                    custom_accessory_serial_no=unit.serial_no, custom_source_job=unit.installation_job,
                    custom_is_subscription=0,
                    description=_("Installation of {0} {1} on {2}").format(
                        unit.item_type, unit.serial_no, frappe.utils.escape_html(vehicle.name)
                    ),
                )
                billing_items.append({
                    "v_customer_id": v_customer_id, "v_branch": v_branch, "tpin": tpin,
                    "inv_currency_mode": mode, "inv_currency": currency, "inv_vehicle_group": group,
                    "vehicle_classification": v_class, "invoice_item": line,
                })

            v_last_billed = frappe.db.get_value("Vehicle", vehicle.name, "custom_last_billed_upto_date")
            month_is_covered = covered_days(advance_coverage, month_start, month_end) > 0
            if not company and v_last_billed and getdate(v_last_billed) >= month_end and not month_is_covered:
                has_unbilled_chargeable = False
                for r in vehicle_doc.get("custom_vehicle_item", []):
                    r_status = getattr(r, "status", None) if not isinstance(r, dict) else r.get("status")
                    r_item = getattr(r, "item", None) if not isinstance(r, dict) else r.get("item")
                    r_chg = getattr(r, "is_chargeable", None) if not isinstance(r, dict) else r.get("is_chargeable")
                    if r_status == "Installed" and r_item and cint(r_chg) == 1 and is_vehicle_item_eligible_for_invoice(vehicle_doc, r_item, month_end):
                        has_unbilled_chargeable = True
                        break
                if not has_unbilled_chargeable:
                    continue

            v_class = get_vehicle_classification(vehicle.name, month_end)
            inv_currency_mode, inv_currency, inv_vehicle_group = _resolve_currency_and_group(billing_currency, v_class)

            items_in_month = _collect_month_candidate_items(
                vehicle.name, vehicle_doc, original_customer_id, month_start, month_end, invoice_start_date, is_advance, v_class
            )

            covered_vehicle_items = set()
            if month_is_covered:
                for row in vehicle_doc.get("custom_vehicle_item", []):
                    installation_date = row.get("date_of_installation") or row.date
                    if (
                        row.item and not row.get("serial_no") and installation_date and getdate(installation_date) <= month_end
                        and cint(row.is_chargeable)
                    ):
                        covered_vehicle_items.add(row.item)
                        items_in_month.setdefault(row.item, None)

            for item, last_act_date in items_in_month.items():
                from fleet.custom_py.device_sim import get_device_classification, get_device_group, get_primary_device_group

                classification_group = get_device_group(item)
                if (classification_group or "").casefold() not in ("gps device", "dashcam"):
                    classification_group = get_primary_device_group(vehicle_doc, month_end) or classification_group
                v_class = get_device_classification(vehicle.name, classification_group, month_end)
                inv_currency_mode, inv_currency, inv_vehicle_group = _resolve_currency_and_group(billing_currency, v_class)
                item_type = frappe.db.get_value("Item", item, "custom_item_type")
                if item_type in SERIES:
                    continue
                is_sim = (item_type or "").strip().casefold() == "sim"
                if not (is_type_charge_enabled(item_type, "installation") or is_type_charge_enabled(item_type, "subscription")):
                    continue
                if item not in covered_vehicle_items and not (is_vehicle_item_chargeable(vehicle_doc, item) if company else is_vehicle_item_eligible_for_invoice(vehicle_doc, item, month_end)):
                    continue

                install_date = _get_item_installation_date(vehicle.name, vehicle_doc, item, month_start)
                should_skip, item_is_removed_flag, status_log = _resolve_item_removal_status(
                    vehicle_doc, vehicle.name, item, month_start, month_end
                )
                if should_skip:
                    continue

                inst_y = install_date.year
                inst_m = install_date.month

                if (b_y > inst_y) or (b_y == inst_y and b_m >= inst_m):
                    # --- CONDITION A: INSTALLATION CHARGE ---
                    already_charged_installation = any(
                        b.get("invoice_item", {}).get("custom_vehicle") == vehicle.name
                        and b.get("invoice_item", {}).get("item_code") == item
                        and b.get("invoice_item", {}).get("custom_is_installation") == 1
                        for b in billing_items
                    )
                    installation_is_covered = (
                        item in covered_vehicle_items and item in advance_installation_items
                    ) or (
                        covered_days(advance_coverage, install_date, install_date) > 0
                        and is_item_charge_enabled(item, "subscription")
                    )
                    if is_type_charge_enabled(item_type, "installation") and not already_charged_installation and (
                        installation_is_covered
                        or (
                            (company or not is_vehicle_item_billed(vehicle_doc, item))
                            and not is_item_billed_in_other_submitted_invoice(
                                vehicle.name, item, include_drafts=True, company=company
                            )
                        )
                    ):
                        rate = _resolve_installation_rate(
                            v_customer_id, v_customer, vehicle, item, install_date, inv_currency, usd_to_local, company=company
                        )
                        installation_item = _build_installation_invoice_item(
                            item=item, rate=rate, vehicle=vehicle, vehicle_doc=vehicle_doc,
                            target_date=target_date, b_m=b_m, b_month_label=b_month["label"],
                            v_class=v_class, item_is_removed_flag=item_is_removed_flag,
                        )
                        if installation_is_covered:
                            reference_date = install_date
                            if not covered_days(advance_coverage, reference_date, reference_date):
                                reference_date = max(month_start, invoice_start_date)
                            waive_installation(
                                installation_item,
                                advance_waiver_reason(advance_coverage, reference_date, reference_date),
                            )
                        billing_items.append({
                            "v_customer_id": v_customer_id,
                            "v_branch": v_branch,
                            "tpin": tpin,
                            "inv_currency_mode": inv_currency_mode,
                            "inv_currency": inv_currency,
                            "inv_vehicle_group": inv_vehicle_group,
                            "vehicle_classification": v_class,
                            "invoice_item": installation_item,
                        })

                    if is_sim:
                        continue

                    # --- CONDITION B: SUBSCRIPTION CHARGE ---
                    sub_item = _build_subscription_invoice_item(
                        v_customer=v_customer,
                        v_class=v_class,
                        billing_currency=billing_currency,
                        target_date=target_date,
                        b_y=b_y,
                        b_m=b_m,
                        b_month_label=b_month["label"],
                        vehicle=vehicle,
                        vehicle_doc=vehicle_doc,
                        item=item,
                        install_date=install_date,
                        status_log=status_log,
                        last_act_date=last_act_date,
                        item_is_removed_flag=item_is_removed_flag,
                        is_partial=is_partial,
                        is_advance=is_advance,
                        waive_subscription=waive_subscription,
                        v_last_billed=None if company else v_last_billed,
                        month_start=month_start,
                        month_end=month_end,
                        invoice_start_date=invoice_start_date,
                        invoice_end_date=invoice_end_date,
                        advance_coverage=advance_coverage,
                        company=company,
                    )
                    if sub_item:
                        billing_items.append({
                            "v_customer_id": v_customer_id,
                            "v_branch": v_branch,
                            "tpin": tpin,
                            "inv_currency_mode": inv_currency_mode,
                            "inv_currency": inv_currency,
                            "inv_vehicle_group": inv_vehicle_group,
                            "vehicle_classification": v_class,
                            "invoice_item": sub_item,
                        })

    return billing_items


def _group_billing_items(billing_items, customer_modes):
    from fleet.custom_py.invoice_grouping import group_billing_items

    return group_billing_items(billing_items, customer_modes)

def _resolve_billing_company(target_customer: Any) -> Tuple[Optional[str], str]:
    """
    Resolves the billing company name and its default currency.
    """
    company_name = target_customer.get("custom_billing_company") or target_customer.represents_company or frappe.defaults.get_user_default("Company")
    if not company_name:
        companies = frappe.get_all("Company", limit=1)
        company_name = companies[0].name if companies else None
    company_currency = frappe.db.get_value("Company", company_name, "default_currency") if company_name else "ZMW"
    if not company_currency:
        company_currency = "ZMW"
    return company_name, company_currency


def _prepare_generated_invoice_taxes(inv):
    """Leave generated drafts tax-free so users can configure invoice taxes."""
    inv.flags.dont_auto_add_taxes = True
    inv.taxes_and_charges = None
    inv.set("taxes", [])
    inv.calculate_taxes_and_totals()


def _consolidate_payment_schedule(inv: Any) -> None:
    """
    Consolidates payment schedule entries with identical due dates and normalizes invoice portions.
    """
    if not inv.get("payment_schedule"):
        return

    dates = [str(ps.due_date) for ps in inv.payment_schedule if ps.due_date]
    if len(dates) == len(set(dates)):
        return

    payment_schedule_map = {}
    for ps in inv.payment_schedule:
        d = str(ps.due_date)
        if d in payment_schedule_map:
            payment_schedule_map[d]["payment_amount"] += flt(ps.payment_amount or 0)
            payment_schedule_map[d]["outstanding_amount"] += flt(ps.outstanding_amount or 0)
        else:
            payment_schedule_map[d] = {
                "due_date": ps.due_date,
                "invoice_portion": flt(ps.invoice_portion or 0),
                "payment_amount": flt(ps.payment_amount or 0),
                "outstanding_amount": flt(ps.outstanding_amount or 0),
            }

    inv.payment_schedule = []
    total_amount = sum(v["payment_amount"] for v in payment_schedule_map.values())
    for d, data in payment_schedule_map.items():
        inv.append("payment_schedule", {
            "due_date": data["due_date"],
            "invoice_portion": round((data["payment_amount"] / total_amount * 100), 2) if total_amount else 100.0,
            "payment_amount": data["payment_amount"],
            "outstanding_amount": data["outstanding_amount"],
        })


def _build_fleet_json_structures(inv: Any, invoice_start_date: Any) -> None:
    """
    Builds and populates custom_fleet_data_json, custom_cb_fleet_data_json, and custom_installation_data_json.
    """
    fleet_json_data = {}
    cb_fleet_json_data = {}
    installation_json_data = []

    for item_row in inv.items:
        reg_no = getattr(item_row, "custom_registration_number", None) or ""
        item_code = item_row.item_code
        v_type = (getattr(item_row, "custom_vehicle_type", "") or "").upper()
        is_inst = getattr(item_row, "custom_is_installation", 0)

        if is_inst:
            v_name = getattr(item_row, "custom_vehicle", None) or reg_no
            serial = item_row.get("custom_accessory_serial_no")
            job = item_row.get("custom_source_job")
            v_inst_date = None
            if serial and job:
                installed = frappe.db.get_value("Vehicle Item", {
                    "parent": v_name, "serial_no": serial, "installation_job": job,
                }, ["item", "date_of_installation"], as_dict=True)
                if installed:
                    item_code = installed.item
                    v_inst_date = str(installed.date_of_installation)
            elif v_name and frappe.db.exists("Vehicle", v_name):
                v_item_dates = frappe.db.get_all(
                    "Vehicle Item",
                    filters={"parent": v_name, "item": item_code},
                    fields=["date_of_installation", "date"],
                    order_by="date asc",
                    limit=1,
                )
                if not v_item_dates:
                    v_item_dates = frappe.db.get_all(
                        "Vehicle Item",
                        filters={"parent": v_name, "status": "Installed"},
                        fields=["date_of_installation", "date"],
                        order_by="date asc",
                        limit=1,
                    )
                if v_item_dates and (v_item_dates[0].date_of_installation or v_item_dates[0].date):
                    v_inst_date = str(v_item_dates[0].date_of_installation or v_item_dates[0].date)
                else:
                    v_log = frappe.db.get_all(
                        "GPS Installation Status Log",
                        filters={"vehicle": v_name, "event_type": "Installed"},
                        fields=["event_date"],
                        order_by="event_date asc",
                        limit=1,
                    )
                    if v_log and v_log[0].event_date:
                        v_inst_date = str(v_log[0].event_date)

            if not v_inst_date:
                v_inst_date = str(invoice_start_date)

            item_details = frappe.db.get_value("Item", item_code, ["custom_item_type", "brand"], as_dict=True) or {}
            item_type_val = item_details.get("custom_item_type") or frappe.db.get_value("Item", item_code, "item_group") or ""

            installation_json_data.append({
                **({"serial_no": serial, "job": job} if serial else {}),
                "qty": item_row.get("qty") or 1,
                "license_plate": reg_no,
                "item_type": item_type_val,
                "code": item_code,
                "brand": item_details.get("brand", ""),
                "model": "",
                "rate": item_row.rate,
                "original_rate": getattr(item_row, "custom_original_rate", item_row.rate),
                "installation_date": v_inst_date,
                "active": 1,
                "is_installation_charged": 1 if getattr(item_row, "custom_billing_decision", "") == "Chargeable" else 0,
                "billing_decision": getattr(item_row, "custom_billing_decision", ""),
            })
        elif v_type in ["LOCAL", "CB"]:
            v_name = getattr(item_row, "custom_vehicle", None) or reg_no
            v_inst_date = None
            if v_name and frappe.db.exists("Vehicle", v_name):
                v_item_dates = frappe.db.get_all(
                    "Vehicle Item",
                    filters={"parent": v_name, "parenttype": "Vehicle", "item": item_code},
                    fields=["date_of_installation", "date"],
                    order_by="date_of_installation asc, date asc",
                    limit=1,
                )
                if v_item_dates and (v_item_dates[0].date_of_installation or v_item_dates[0].date):
                    v_inst_date = str(v_item_dates[0].date_of_installation or v_item_dates[0].date)

            if not v_inst_date:
                v_inst_date = str(invoice_start_date)

            last_act = getattr(item_row, "custom_last_activity_date", None)
            last_act_str = str(last_act) if last_act else ""

            month_keys = {}
            if last_act_str:
                b_month_date = getattr(item_row, "custom_billing_month", None)
                if b_month_date:
                    b_month_date = getdate(b_month_date)
                    month_abbrev = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"][b_month_date.month - 1]
                    year_short = str(b_month_date.year)[-2:]
                    m_key = f"{month_abbrev}_{year_short}"
                    b_decision = getattr(item_row, "custom_billing_decision", "") or "Chargeable"
                    month_keys[m_key] = 1 if b_decision == "Chargeable" else 0
                    month_keys[f"{m_key}_decision"] = b_decision
                    month_keys[f"{m_key}_rate"] = flt(item_row.rate or item_row.custom_original_rate or 0)
                    month_keys[f"{m_key}_last_activity_date"] = last_act_str
                    month_keys[f"{m_key}_previous_activity_date"] = last_act_str

            v_name = getattr(item_row, "custom_vehicle", "") or reg_no
            target_fleet_dict = cb_fleet_json_data if v_type == "CB" else fleet_json_data
            if reg_no:
                if reg_no not in target_fleet_dict:
                    target_fleet_dict[reg_no] = {
                        "device_number": item_code,
                        "fleet_number": v_name,
                        "registration_number": reg_no,
                        "vehicle_no": v_name,
                        "date_of_installation": v_inst_date,
                        "comments": getattr(item_row, "custom_comment", "") or "",
                        "last_activity_date": last_act_str,
                        "previous_activity_date": last_act_str,
                    }
                    target_fleet_dict[reg_no].update(month_keys)
                else:
                    if last_act_str:
                        target_fleet_dict[reg_no]["last_activity_date"] = last_act_str
                        target_fleet_dict[reg_no]["previous_activity_date"] = last_act_str
                        target_fleet_dict[reg_no].update(month_keys)

    inv.custom_fleet_data_json = json.dumps(list(fleet_json_data.values()))
    inv.custom_cb_fleet_data_json = json.dumps(list(cb_fleet_json_data.values()))
    inv.custom_installation_data_json = json.dumps(installation_json_data)


def _create_sales_invoice_from_group(
    group: Dict[str, Any],
    customer_map: Dict[str, Any],
    company_name: Optional[str],
    company_currency: str,
    invoice_start_date: Any,
    invoice_end_date: Any,
    current_date: Any,
    is_partial: bool,
    usd_to_local: float,
    company_override: bool = False,
) -> Optional[str]:
    """
    Builds, configures, and saves a Sales Invoice from a grouped collection of items.
    """
    has_chargeable = False
    for item_data in group["items"]:
        if item_data.get("custom_billing_decision") == "Chargeable":
            if item_data.get("custom_is_installation") == 1 or flt(item_data.get("custom_final_rate", 0.0)) > 0.0:
                has_chargeable = True
                break
    has_advance_waivers = any(
        item.get("custom_waived")
        and (item.get("custom_waiver_reason") or "").startswith("Annual advance coverage - ")
        for item in group["items"]
    )
    if not has_chargeable and not has_advance_waivers and not any(
        item.get("custom_included") for item in group["items"]
    ):
        return None

    inv = frappe.new_doc("Sales Invoice")
    inv.ignore_pricing_rule = 1
    customer = customer_map.get(group["customer"])
    classification = customer.get("custom_customer_classification") if customer else None
    effective_date = customer.get("custom_conversion_effective_date") if customer else None
    is_white = classification in (WHITE_COMPANY, "White") and (
        not effective_date or getdate(current_date) >= getdate(effective_date)
    )
    if not company_override:
        if classification in (WHITE_COMPANY, "White", BLACK_COMPANY, "Black"):
            company_name = WHITE_COMPANY if is_white else BLACK_COMPANY
            company_currency = frappe.db.get_value("Company", company_name, "default_currency") or company_currency
        elif classification:
            company_name = classification
            company_currency = frappe.db.get_value("Company", company_name, "default_currency") or company_currency
    if company_name:
        inv.company = company_name
    inv.customer = group["customer"]
    if customer:
        inv.custom_enable_notification = customer.get("custom_enable_notification") or 0
        inv.custom_custom_email_1 = customer.get("email") or customer.get("custom_email_1")
        inv.custom_custom_email_2 = customer.get("custom_email_2")
        inv.custom_custom_email_3 = customer.get("custom_email_3")
    inv.due_date = current_date
    inv.posting_date = current_date
    inv.custom_billing_start_date = invoice_start_date
    inv.custom_billing_end_date = invoice_end_date
    inv.custom_branch = group["branch"]
    inv.custom_tpin = group["tpin"]
    inv.custom_partial_invoice = 1 if is_partial else 0
    curr_mode = group["currency_mode"]
    if curr_mode not in ["USD", "LOCAL"]:
        curr_mode = group["currency_type"] if group["currency_type"] in ["USD", "LOCAL"] else "LOCAL"
    inv.custom_billing_currency_mode = curr_mode

    if group["vehicle_group"]:
        inv.custom_vehicle_group = group["vehicle_group"]
    else:
        classes = list(group["vehicle_classifications"])
        if len(classes) > 1:
            inv.custom_vehicle_group = "Mixed"
        elif len(classes) == 1:
            inv.custom_vehicle_group = "CB" if classes[0] == "CB" else "Local"
        else:
            inv.custom_vehicle_group = "Mixed"

    if group["currency_type"] == "USD":
        inv.currency = "USD"
        inv.conversion_rate = usd_to_local
        inv.custom_conversion_rate = usd_to_local
    else:
        inv.currency = company_currency
        inv.conversion_rate = 1.0
        inv.custom_conversion_rate = usd_to_local

    for item_data in group["items"]:
        inv.append("items", item_data)

    from fleet.custom_py.sales_order_payments import link_generated_invoice_orders

    link_generated_invoice_orders(inv)
    inv.set_missing_values()

    c_name = company_name or inv.company
    target_currency = inv.currency
    party_accounts = frappe.get_all(
        "Party Account",
        filters={"parent": group["customer"], "parenttype": "Customer", "company": c_name},
        pluck="account",
    )
    account_filters = {
        "company": c_name,
        "account_type": "Receivable",
        "account_currency": target_currency,
        "is_group": 0,
        "disabled": 0,
    }
    debit_to = None
    if party_accounts:
        debit_to = frappe.db.get_value(
            "Account", {**account_filters, "name": ["in", party_accounts]}, "name"
        )
    if not debit_to:
        if target_currency == "USD":
            usd_receivable = frappe.get_cached_value(
                "Company", c_name, "custom_default_usd_receivable_account"
            )
            if usd_receivable:
                debit_to = frappe.db.get_value(
                    "Account", {**account_filters, "name": usd_receivable}, "name"
                )
    if not debit_to:
        default_receivable = frappe.get_cached_value("Company", c_name, "default_receivable_account")
        if default_receivable:
            debit_to = frappe.db.get_value("Account", {**account_filters, "name": default_receivable}, "name")
            if not debit_to and target_currency != company_currency:
                allow_multi_currency = frappe.db.get_single_value(
                    "Accounts Settings", "allow_multi_currency_invoices_against_single_party_account"
                )
                if allow_multi_currency:
                    debit_to = frappe.db.get_value(
                        "Account",
                        {**account_filters, "name": default_receivable, "account_currency": company_currency},
                        "name",
                    )
                    if debit_to and flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local")) <= 0:
                        frappe.throw(_("Set a valid USD to local exchange rate in Fleet Billing Settings."))
    if not debit_to:
        frappe.throw(
            _("No active {0} Receivable account is configured for Company {1}. "
              "Configure a matching account for Customer {2}, or enable multi-currency invoices "
              "and configure a valid company-currency default receivable account.").format(
                target_currency, c_name, group["customer"]
            ),
            title=_("Missing Receivable Account"),
        )
    inv.debit_to = debit_to

    for idx, item in enumerate(inv.items, 1):
        item.idx = idx
        if item.custom_final_rate is not None:
            if item.custom_billing_decision == "Waived" or item.custom_final_rate == 0.0:
                item.price_list_rate = 0.0
            elif item.custom_original_rate is not None:
                item.price_list_rate = item.custom_original_rate
            else:
                item.price_list_rate = item.custom_final_rate
            item.rate = item.custom_final_rate
            item.amount = item.custom_final_rate * item.qty

    _prepare_generated_invoice_taxes(inv)

    from fleet.custom_py.sales_order_payments import allocate_generated_order_advances

    allocate_generated_order_advances(inv)

    for idx, item in enumerate(inv.items, 1):
        item.idx = idx

    _consolidate_payment_schedule(inv)

    if inv.currency == "USD":
        inv.custom_local_equivalent_amount = inv.grand_total * usd_to_local
    else:
        inv.custom_local_equivalent_amount = inv.grand_total

    _build_fleet_json_structures(inv, invoice_start_date)

    inv.insert(ignore_permissions=True)
    # Party defaults can refill the template during validation without adding rows.
    if inv.taxes_and_charges:
        inv.db_set("taxes_and_charges", None, update_modified=False)
    return inv.name


def get_sales_invoice_vehicles(doc):
    """
    Extracts all unique vehicle IDs linked to a Sales Invoice from its items and JSON structures.
    """
    vehicles = set()
    for item in (doc.get("items") or []):
        v = item.get("custom_vehicle")
        if v and frappe.db.exists("Vehicle", v):
            vehicles.add(v)
        elif item.get("custom_registration_number"):
            reg = item.custom_registration_number
            v_name = (
                frappe.db.get_value("Vehicle", reg, "name")
                or frappe.db.get_value("Vehicle", {"license_plate": reg}, "name")
                or frappe.db.get_value("Vehicle", {"custom_cleaned_licence_plate_number": reg}, "name")
            )
            if v_name:
                vehicles.add(v_name)

    for jf in ["custom_fleet_data_json", "custom_cb_fleet_data_json", "custom_installation_data_json"]:
        raw = doc.get(jf)
        if raw:
            rows = json.loads(raw) if isinstance(raw, str) else raw
            for r in rows:
                v = r.get("vehicle_no") or r.get("custom_vehicle") or r.get("vehicle")
                if v and frappe.db.exists("Vehicle", v):
                    vehicles.add(v)
                else:
                    reg = r.get("registration_number") or r.get("license_plate")
                    if reg:
                        v_name = (
                            frappe.db.get_value("Vehicle", reg, "name")
                            or frappe.db.get_value("Vehicle", {"license_plate": reg}, "name")
                            or frappe.db.get_value("Vehicle", {"custom_cleaned_licence_plate_number": reg}, "name")
                        )
                        if v_name:
                            vehicles.add(v_name)
    for row in doc.get("custom_advance_vehicle_details", []):
        if row.vehicle and frappe.db.exists("Vehicle", row.vehicle):
            vehicles.add(row.vehicle)
    return list(vehicles)


def get_vehicle_last_billed_date_excluding(vehicle_name, exclude_invoice_name=None):
    """
    Finds the maximum billed date among remaining submitted Sales Invoices (docstatus = 1) for a vehicle.
    """
    item_res = frappe.db.sql("""
        SELECT MAX(COALESCE(si.custom_billing_end_date, si.custom_billing_to, si.posting_date)) as max_date
        FROM `tabSales Invoice Item` sii
        JOIN `tabSales Invoice` si ON si.name = sii.parent
        WHERE si.docstatus = 1
          AND si.name != %s
          AND IFNULL(si.is_return, 0) = 0
          AND (sii.custom_vehicle = %s OR sii.custom_registration_number = %s)
    """, (exclude_invoice_name or "", vehicle_name, vehicle_name), as_dict=True)

    max_date = item_res[0].max_date if item_res and item_res[0].max_date else None

    cust = frappe.db.get_value("Vehicle", vehicle_name, "custom_customer")
    if cust:
        filters = {
            "customer": cust,
            "docstatus": 1,
            "is_return": 0,
            "name": ["!=", exclude_invoice_name or ""],
        }
        candidates = frappe.db.get_all(
            "Sales Invoice",
            filters=filters,
            fields=["name", "custom_billing_end_date", "custom_billing_to", "posting_date", "custom_fleet_data_json", "custom_cb_fleet_data_json", "custom_installation_data_json"]
        )
        for inv in candidates:
            d = inv.custom_billing_end_date or inv.custom_billing_to or inv.posting_date
            if not d:
                continue
            if max_date and getdate(d) <= getdate(max_date):
                continue
            for jf in ["custom_fleet_data_json", "custom_cb_fleet_data_json", "custom_installation_data_json"]:
                raw = inv.get(jf)
                if raw and vehicle_name in str(raw):
                    max_date = d
                    break

    return max_date


def get_customer_last_billed_date_excluding(customer_name, exclude_invoice_name=None):
    """
    Finds the maximum billed date among remaining submitted non-partial Sales Invoices (docstatus = 1) for a customer.
    """
    res = frappe.db.sql("""
        SELECT MAX(COALESCE(custom_billing_end_date, custom_billing_to, posting_date)) as max_date
        FROM `tabSales Invoice`
        WHERE docstatus = 1
          AND customer = %s
          AND name != %s
          AND (custom_partial_invoice IS NULL OR custom_partial_invoice = 0)
    """, (customer_name, exclude_invoice_name or ""), as_dict=True)

    if res and res[0].max_date:
        return res[0].max_date
    return None


def is_item_billed_in_other_submitted_invoice(
    vehicle_name: str,
    item_code: str,
    exclude_invoice_name: str = None,
    paid_only: bool = False,
    include_drafts: bool = False,
    company: Optional[str] = None,
) -> bool:
    """
    Check for installation charges in another submitted Sales Invoice.
    """
    if not vehicle_name or not item_code:
        return False

    vehicle = frappe.get_doc("Vehicle", vehicle_name)
    if paid_only and is_item_charge_enabled(item_code, "subscription"):
        coverage = [
            row for row in get_annual_advance_coverage(vehicle, paid_only=paid_only)
            if row.name != exclude_invoice_name
        ]
        for row in vehicle.get("custom_vehicle_item", []):
            installation_date = row.get("date_of_installation") or row.date
            if row.item == item_code and installation_date and covered_days(coverage, installation_date, installation_date):
                return True

    res = frappe.db.sql(
        """
        SELECT 1
        FROM `tabSales Invoice Item` sii
        JOIN `tabSales Invoice` si ON si.name = sii.parent
        WHERE (si.docstatus = 1 OR (%s = 1 AND si.docstatus = 0))
          AND si.name != %s
          AND IFNULL(si.is_return, 0) = 0
          AND (%s IS NULL OR si.company = %s)
          AND sii.custom_is_installation = 1
          AND IFNULL(sii.custom_waived, 0) = 0
          AND (%s = 0 OR (si.status = 'Paid' AND si.outstanding_amount <= 0 AND IFNULL(sii.custom_waived, 0) = 0))
          AND (sii.custom_vehicle = %s OR sii.custom_registration_number = %s)
          AND TRIM(sii.item_code) = %s
        LIMIT 1
        """,
        (int(include_drafts and not paid_only), exclude_invoice_name or "", company, company, int(paid_only), vehicle_name, vehicle_name, item_code.strip()),
    )
    if res:
        return True

    cust = frappe.db.get_value("Vehicle", vehicle_name, "custom_customer")
    if cust:
        filters = {
            "customer": cust,
            "docstatus": ["in", [0, 1]] if include_drafts and not paid_only else 1,
            "is_return": 0,
            "name": ["!=", exclude_invoice_name or ""],
        }
        if company:
            filters["company"] = company
        if paid_only:
            filters.update({"status": "Paid", "outstanding_amount": ["<=", 0]})
        candidates = frappe.db.get_all(
            "Sales Invoice",
            filters=filters,
            fields=["custom_fleet_data_json", "custom_cb_fleet_data_json", "custom_installation_data_json"]
        )
        for inv in candidates:
            raw = inv.get("custom_installation_data_json")
            if raw:
                rows = frappe.parse_json(raw)
                for row in rows:
                    vehicle = row.get("vehicle_no") or row.get("custom_vehicle") or row.get("vehicle")
                    code = row.get("item_code") or row.get("item")
                    if not row.get("is_installation_charged", 1):
                        continue
                    if vehicle == vehicle_name and str(code or "").strip() == item_code.strip():
                        return True

    return False


def update_vehicle_billed_status_on_submit(doc, vehicles=None, default_billing_date=None):
    """
    On Sales Invoice submission:
    1. Updates each vehicle's `custom_last_billed_upto_date` based on invoice billing dates.
    2. Marks `billed = 1` on `tabVehicle Item` for installation items included in the invoice for that vehicle.
    """
    if isinstance(doc, str):
        doc = frappe.get_doc("Sales Invoice", doc)

    if not default_billing_date:
        default_billing_date = (
            doc.get("custom_billing_end_date")
            or doc.get("custom_billing_to")
            or doc.get("posting_date")
        )

    if vehicles is None:
        vehicles = get_sales_invoice_vehicles(doc)

    vehicle_items_map = {}
    vehicle_dates_map = {}

    for item in (doc.get("items") or []):
        v = item.get("custom_vehicle")
        if not v and item.get("custom_registration_number"):
            reg = str(item.get("custom_registration_number")).strip()
            v = (
                frappe.db.get_value("Vehicle", reg, "name")
                or frappe.db.get_value("Vehicle", {"license_plate": reg}, "name")
                or frappe.db.get_value("Vehicle", {"custom_cleaned_licence_plate_number": reg}, "name")
            )
        if not v and len(vehicles) == 1:
            v = vehicles[0]

        if not v:
            continue

        item_code = (item.get("item_code") or "").strip()
        if item_code and cint(item.get("custom_is_installation")) and not item.get("custom_accessory_serial_no"):
            vehicle_items_map.setdefault(v, set()).add(item_code)

        item_month = item.get("custom_billing_month")
        if item.get("custom_service_to"):
            item_end = getdate(item.custom_service_to)
        elif item_month:
            item_end = get_last_day(getdate(item_month))
        else:
            item_end = getdate(default_billing_date) if default_billing_date else None
        if item_end and default_billing_date:
            item_end = min(item_end, getdate(default_billing_date))

        if item_end:
            if v not in vehicle_dates_map or item_end > vehicle_dates_map[v]:
                vehicle_dates_map[v] = item_end

    for jf in ["custom_installation_data_json"]:
        raw = doc.get(jf)
        if raw:
            rows = json.loads(raw) if isinstance(raw, str) else raw
            for r in rows:
                v = r.get("vehicle_no") or r.get("custom_vehicle") or r.get("vehicle")
                if not v or not frappe.db.exists("Vehicle", v):
                    reg = r.get("registration_number") or r.get("license_plate")
                    if reg:
                        v = (
                            frappe.db.get_value("Vehicle", reg, "name")
                            or frappe.db.get_value("Vehicle", {"license_plate": reg}, "name")
                            or frappe.db.get_value("Vehicle", {"custom_cleaned_licence_plate_number": reg}, "name")
                        )
                if not v and len(vehicles) == 1:
                    v = vehicles[0]

                if not v:
                    continue

                code = (r.get("item_code") or r.get("item") or "").strip()
                if code:
                    vehicle_items_map.setdefault(v, set()).add(code)

    all_vehicles = set(vehicles) | set(vehicle_dates_map.keys()) | set(vehicle_items_map.keys())

    # 1. Update Vehicle custom_last_billed_upto_date
    for v_name in all_vehicles:
        if not frappe.db.exists("Vehicle", v_name):
            continue
        v_date = vehicle_dates_map.get(v_name) or default_billing_date
        if v_date:
            previous_date = frappe.db.get_value("Vehicle", v_name, "custom_last_billed_upto_date")
            if previous_date:
                v_date = max(getdate(previous_date), getdate(v_date))
            frappe.db.set_value("Vehicle", v_name, "custom_last_billed_upto_date", v_date, update_modified=False)
            frappe.clear_document_cache("Vehicle", v_name)

    # 2. Mark installation items billed only when their invoice is fully paid.
    for v_name, item_codes in vehicle_items_map.items():
        if not frappe.db.exists("Vehicle", v_name) or not item_codes:
            continue
        for code in item_codes:
            frappe.db.sql(
                """
                UPDATE `tabVehicle Item`
                SET billed = %s
                WHERE parent = %s AND TRIM(item) = %s
                """,
                (int(is_item_billed_in_other_submitted_invoice(v_name, code, paid_only=True)), v_name, code),
            )
        frappe.clear_document_cache("Vehicle", v_name)

    for v_name in all_vehicles:
        _update_subscription_billed_status(v_name)


def _subscription_period_is_covered(intervals: list, start_date, end_date) -> bool:
    next_date = start_date
    for start, end in sorted(intervals):
        if start > next_date:
            break
        next_date = max(next_date, add_days(end, 1))
    return next_date > end_date


def _get_subscription_intervals(vehicle, paid_only: bool = False, include_drafts: bool = False, company: Optional[str] = None, exclude_invoice: Optional[str] = None) -> dict:
    annual_coverage = get_annual_advance_coverage(vehicle, company=company)
    coverage_rows = frappe.db.sql(
        """SELECT detail.item_code, detail.custom_custom_biling_month, detail.custom_waived,
                  detail.custom_billing_month, detail.custom_service_from, detail.custom_service_to,
                  detail.custom_waiver_reason,
                  invoice.custom_billing_start_date, invoice.custom_billing_from,
                  invoice.custom_billing_end_date, invoice.custom_billing_to,
                  invoice.posting_date
           FROM `tabSales Invoice Item` detail
           INNER JOIN `tabSales Invoice` invoice ON invoice.name = detail.parent
           WHERE (invoice.docstatus = 1 OR (%(include_drafts)s = 1 AND invoice.docstatus = 0))
             AND IFNULL(invoice.is_return, 0) = 0
             AND (%(company)s IS NULL OR invoice.company = %(company)s)
             AND (%(paid_only)s = 0 OR (invoice.status = 'Paid' AND invoice.outstanding_amount <= 0))
             AND invoice.name != %(exclude_invoice)s
             AND detail.custom_is_subscription = 1
             AND (IFNULL(detail.custom_waived, 0) = 0 OR detail.custom_billing_decision = 'Chargeable')
             AND (detail.custom_vehicle = %(vehicle)s
                  OR detail.custom_registration_number = %(vehicle)s
                  OR detail.custom_registration_number = %(plate)s)""",
        {"vehicle": vehicle.name, "plate": vehicle.license_plate or vehicle.name,
         "paid_only": int(paid_only), "include_drafts": int(include_drafts and not paid_only), "company": company,
         "exclude_invoice": exclude_invoice or ""},
        as_dict=True,
    )
    intervals = {}
    for row in coverage_rows:
        start = getdate(row.custom_billing_start_date or row.custom_billing_from or row.posting_date)
        end = getdate(row.custom_billing_end_date or row.custom_billing_to or row.posting_date)
        start = max(start, getdate(row.custom_service_from)) if row.custom_service_from else start
        end = min(end, getdate(row.custom_service_to)) if row.custom_service_to else end
        if row.custom_billing_month:
            month = getdate(row.custom_billing_month)
            start, end = max(start, month), min(end, get_last_day(month))
        elif row.custom_custom_biling_month:
            month_number = cint(row.custom_custom_biling_month)
            year = start.year + int(month_number < start.month)
            month = getdate(f"{year}-{month_number:02d}-01")
            start = max(start, month)
            end = min(end, get_last_day(month))
        if start <= end:
            periods = [(start, end)]
            if row.custom_waived and (row.custom_waiver_reason or "").startswith("Annual advance coverage - "):
                periods = uncovered_periods(annual_coverage, start, end)
            intervals.setdefault(row.item_code.strip(), []).extend(periods)

    if paid_only:
        annual_coverage = get_annual_advance_coverage(vehicle, paid_only=True)
    if annual_coverage:
        for row in vehicle.get("custom_vehicle_item", []):
            if row.item and is_item_charge_enabled(row.item, "subscription"):
                intervals.setdefault(row.item.strip(), []).extend(
                    (getdate(coverage.start_date), getdate(coverage.end_date))
                    for coverage in annual_coverage
                )
    return intervals


def _update_subscription_billed_status(vehicle_name: str):
    if not frappe.db.exists("Vehicle", vehicle_name):
        return
    vehicle = frappe.get_doc("Vehicle", vehicle_name)
    target_date = vehicle.get("custom_last_billed_upto_date")
    intervals = _get_subscription_intervals(vehicle, paid_only=True)
    paid_advance_periods = get_annual_advance_coverage(vehicle, paid_only=True)
    for row in vehicle.get("custom_vehicle_item", []):
        subscription_enabled = is_item_charge_enabled(row.item, "subscription")
        installation_date = row.get("date_of_installation") or row.date
        covered = False
        if (
            subscription_enabled and target_date and installation_date
            and getdate(installation_date) <= getdate(target_date)
        ):
            coverage_start = getdate(installation_date)
            for period in paid_advance_periods:
                if getdate(period.start_date) <= getdate(target_date) <= getdate(period.end_date):
                    coverage_start = max(coverage_start, getdate(period.start_date))
                    break
            covered = _subscription_period_is_covered(
                intervals.get((row.item or "").strip(), []),
                coverage_start, getdate(target_date),
            )
        frappe.db.set_value(
            "Vehicle Item", row.name, "subscription_billed", int(covered), update_modified=False
        )
    frappe.clear_document_cache("Vehicle", vehicle_name)


def revert_vehicle_billed_status_on_cancel(doc, vehicles=None):
    """
    On Sales Invoice cancellation:
    1. Reverts each vehicle's `custom_last_billed_upto_date` to the max date from remaining submitted invoices.
    2. For items included in this invoice, resets `billed = 0` if not present in any other submitted invoice.
    """
    if isinstance(doc, str):
        doc = frappe.get_doc("Sales Invoice", doc)

    if vehicles is None:
        vehicles = get_sales_invoice_vehicles(doc)

    vehicle_items_map = {}
    for item in (doc.get("items") or []):
        v = item.get("custom_vehicle")
        if not v and item.get("custom_registration_number"):
            reg = str(item.get("custom_registration_number")).strip()
            v = (
                frappe.db.get_value("Vehicle", reg, "name")
                or frappe.db.get_value("Vehicle", {"license_plate": reg}, "name")
                or frappe.db.get_value("Vehicle", {"custom_cleaned_licence_plate_number": reg}, "name")
            )
        if not v and len(vehicles) == 1:
            v = vehicles[0]

        item_code = (item.get("item_code") or "").strip()
        if v and item_code:
            vehicle_items_map.setdefault(v, set()).add(item_code)

    for jf in ["custom_fleet_data_json", "custom_cb_fleet_data_json", "custom_installation_data_json"]:
        raw = doc.get(jf)
        if raw:
            rows = json.loads(raw) if isinstance(raw, str) else raw
            for r in rows:
                v = r.get("vehicle_no") or r.get("custom_vehicle") or r.get("vehicle")
                if not v or not frappe.db.exists("Vehicle", v):
                    reg = r.get("registration_number") or r.get("license_plate")
                    if reg:
                        v = (
                            frappe.db.get_value("Vehicle", reg, "name")
                            or frappe.db.get_value("Vehicle", {"license_plate": reg}, "name")
                            or frappe.db.get_value("Vehicle", {"custom_cleaned_licence_plate_number": reg}, "name")
                        )
                if not v and len(vehicles) == 1:
                    v = vehicles[0]

                if not v:
                    continue

                code = (r.get("item_code") or r.get("item") or "").strip()
                if code:
                    vehicle_items_map.setdefault(v, set()).add(code)

    all_vehicles = set(vehicles) | set(vehicle_items_map.keys())

    # 1. Revert Vehicle custom_last_billed_upto_date
    for v_name in all_vehicles:
        if not frappe.db.exists("Vehicle", v_name):
            continue
        prev_v_date = get_vehicle_last_billed_date_excluding(v_name, exclude_invoice_name=doc.name)
        frappe.db.set_value("Vehicle", v_name, "custom_last_billed_upto_date", prev_v_date, update_modified=False)
        frappe.clear_document_cache("Vehicle", v_name)

    # 2. Reset billed = 0 for items not billed in another submitted invoice
    for v_name, item_codes in vehicle_items_map.items():
        if not frappe.db.exists("Vehicle", v_name) or not item_codes:
            continue
        for code in item_codes:
            if not is_item_billed_in_other_submitted_invoice(v_name, code, exclude_invoice_name=doc.name, paid_only=True):
                frappe.db.sql(
                    """
                    UPDATE `tabVehicle Item`
                    SET billed = 0
                    WHERE parent = %s AND TRIM(item) = %s
                    """,
                    (v_name, code),
                )
        frappe.clear_document_cache("Vehicle", v_name)

    refresh_paid_billing_flags(doc)


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def on_sales_invoice_submit(doc: Document | str, method: str | None = None):
    if isinstance(doc, str):
        doc = frappe.get_doc("Sales Invoice", doc)

    billing_date = doc.get("custom_billing_end_date") or doc.get("custom_billing_to") or doc.get("posting_date")
    if not billing_date:
        return

    # Check if this invoice is a partial invoice
    if doc.get("custom_partial_invoice") is not None:
        is_partial = bool(doc.get("custom_partial_invoice"))
    elif frappe.db.has_column("Customer", "custom_partial_billing"):
        is_partial = bool(frappe.db.get_value("Customer", doc.customer, "custom_partial_billing"))
    else:
        is_partial = False

    vehicles = get_sales_invoice_vehicles(doc)

    # 1. Update Vehicle custom_last_billed_upto_date and mark Vehicle Item billed = 1
    update_vehicle_billed_status_on_submit(doc, vehicles, billing_date)

    refresh_paid_billing_flags(doc)


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def on_sales_invoice_cancel(doc: Document | str, method: str | None = None):
    if isinstance(doc, str):
        doc = frappe.get_doc("Sales Invoice", doc)

    # Check if this invoice was a partial invoice
    if doc.get("custom_partial_invoice") is not None:
        is_partial = bool(doc.get("custom_partial_invoice"))
    elif frappe.db.has_column("Customer", "custom_partial_billing"):
        is_partial = bool(frappe.db.get_value("Customer", doc.customer, "custom_partial_billing"))
    else:
        is_partial = False

    vehicles = get_sales_invoice_vehicles(doc)

    # 1. Revert Vehicle custom_last_billed_upto_date and revert Vehicle Item billed = 0
    revert_vehicle_billed_status_on_cancel(doc, vehicles)



@frappe.whitelist(methods=["POST"])
@handle_api_errors
def process_sales_invoice_vehicle_logic(doc: Document | str, method: str | None = None):
    """
    Validates registration numbers in Sales Invoice Items:
    1. Normalizes custom_registration_number into custom_cleaned_licence_plate_number (uppercase, spaces removed).
    2. Checks if Vehicle record exists or creates a new Vehicle record if none exists.
    3. Prevents redundant updates for the same vehicle across multiple items.
    4. Links custom_vehicle to the Vehicle record name.
    5. Uses frappe.db.set_value with update_modified=False for item and vehicle updates.
    """
    if isinstance(doc, str):
        if doc.startswith("{"):
            doc = frappe.get_doc(json.loads(doc))
        else:
            doc = frappe.get_doc("Sales Invoice", doc)

    if not doc.get("items"):
        return

    processed_vehicles = {}
    is_existing_doc = not doc.is_new()

    for item in doc.items:
        reg_no = (item.get("custom_registration_number") or "").strip()
        if not reg_no:
            if item.get("custom_vehicle"):
                reg_no = item.custom_vehicle
            else:
                continue

        cleaned_plate = reg_no.strip()
        item.custom_cleaned_licence_plate_number = cleaned_plate

        vehicle_name = item.get("custom_vehicle")

        if vehicle_name and frappe.db.exists("Vehicle", vehicle_name):
            if is_existing_doc:
                curr_v_cleaned = frappe.db.get_value("Vehicle", vehicle_name, "custom_cleaned_licence_plate_number")
                if curr_v_cleaned != cleaned_plate:
                    frappe.db.set_value(
                        "Vehicle",
                        vehicle_name,
                        "custom_cleaned_licence_plate_number",
                        cleaned_plate,
                        update_modified=False
                    )
        else:
            if cleaned_plate in processed_vehicles:
                vehicle_name = processed_vehicles[cleaned_plate]
            else:
                if frappe.db.exists("Vehicle", reg_no):
                    vehicle_name = reg_no
                elif frappe.db.exists("Vehicle", cleaned_plate):
                    vehicle_name = cleaned_plate
                else:
                    vehicle_name = frappe.db.get_value(
                        "Vehicle",
                        {"custom_cleaned_licence_plate_number": cleaned_plate},
                        "name"
                    )
                    if not vehicle_name:
                        vehicle_name = frappe.db.get_value(
                            "Vehicle",
                            {"license_plate": reg_no},
                            "name"
                        )

                if vehicle_name:
                    if is_existing_doc:
                        curr_v_cleaned = frappe.db.get_value("Vehicle", vehicle_name, "custom_cleaned_licence_plate_number")
                        if curr_v_cleaned != cleaned_plate:
                            frappe.db.set_value(
                                "Vehicle",
                                vehicle_name,
                                "custom_cleaned_licence_plate_number",
                                cleaned_plate,
                                update_modified=False
                            )
                else:
                    v = frappe.new_doc("Vehicle")
                    v.license_plate = reg_no
                    v.custom_cleaned_licence_plate_number = cleaned_plate
                    if doc.get("customer"):
                        v.custom_customer = doc.customer
                    if doc.get("custom_branch"):
                        v.custom_branch = doc.custom_branch
                    v.insert(ignore_permissions=True)
                    vehicle_name = v.name

                processed_vehicles[cleaned_plate] = vehicle_name

            item.custom_vehicle = vehicle_name

        if doc.get("name") and item.get("name") and not doc.is_new():
            db_vals = frappe.db.get_value(
                "Sales Invoice Item",
                item.name,
                ["custom_cleaned_licence_plate_number", "custom_vehicle"],
                as_dict=True
            )
            if not db_vals or db_vals.get("custom_cleaned_licence_plate_number") != cleaned_plate or db_vals.get("custom_vehicle") != item.custom_vehicle:
                frappe.db.set_value(
                    "Sales Invoice Item",
                    item.name,
                    {
                        "custom_cleaned_licence_plate_number": cleaned_plate,
                        "custom_vehicle": item.custom_vehicle
                    },
                    update_modified=False
                )


def set_pending_customer_approval_date(doc, method=None):
    previous_status = None
    if not doc.is_new():
        previous_status = frappe.db.get_value(
            "Sales Invoice", doc.name, "custom_billing_review_status"
        )

    if (
        doc.custom_billing_review_status == "Pending Customer Approval"
        and previous_status != "Pending Customer Approval"
    ):
        doc.custom_pending_customer_approval_date = add_days(nowdate(), 7)
    elif (
        doc.custom_billing_review_status == "Draft"
        and previous_status == "Pending Customer Approval"
    ):
        doc.custom_pending_customer_approval_date = None


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def before_sales_invoice_submit(doc: Document | str, method: str | None = None):
    for idx, item in enumerate(doc.items, 1):
        item.idx = idx

    if doc.get("payment_schedule"):
        dates = [str(ps.due_date) for ps in doc.payment_schedule if ps.due_date]
        if len(dates) != len(set(dates)):
            payment_schedule_map = {}
            for ps in doc.payment_schedule:
                d = str(ps.due_date)
                if d in payment_schedule_map:
                    payment_schedule_map[d]["payment_amount"] += float(ps.payment_amount or 0)
                    payment_schedule_map[d]["outstanding_amount"] += float(ps.outstanding_amount or 0)
                else:
                    payment_schedule_map[d] = {
                        "due_date": ps.due_date,
                        "invoice_portion": float(ps.invoice_portion or 0),
                        "payment_amount": float(ps.payment_amount or 0),
                        "outstanding_amount": float(ps.outstanding_amount or 0)
                    }
            doc.payment_schedule = []
            total_amount = sum(v["payment_amount"] for v in payment_schedule_map.values())
            for d, data in payment_schedule_map.items():
                doc.append("payment_schedule", {
                    "due_date": data["due_date"],
                    "invoice_portion": round((data["payment_amount"] / total_amount * 100), 2) if total_amount else 100.0,
                    "payment_amount": data["payment_amount"],
                    "outstanding_amount": data["outstanding_amount"]
                })

    doc.calculate_taxes_and_totals()

    usd_to_local = float(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local") or 1.0)
    if doc.currency == "USD":
        doc.custom_local_equivalent_amount = doc.grand_total * usd_to_local
    else:
        doc.custom_local_equivalent_amount = doc.grand_total


@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def check_tpin_existence(tpin: str, docname: str | None = None, doc_type: str = "Customer"):
    if not tpin:
        return {"exists": False}

    customer_filters = {"custom_tpin": tpin}
    if doc_type == "Customer" and docname:
        customer_filters["name"] = ["!=", docname]

    existing_customer = frappe.db.get_value("Customer", customer_filters, "name")
    if existing_customer:
        return {
            "exists": True,
            "doctype": "Customer",
            "docname": existing_customer,
            "type": "Customer",
            "name": existing_customer
        }

    branch_filters = {"tpin": tpin}
    if doc_type == "Customer Branch" and docname:
        branch_filters["name"] = ["!=", docname]

    existing_branch = frappe.db.get_value("Customer Branch", branch_filters, ["name", "customer"], as_dict=True)
    if existing_branch:
        return {
            "exists": True,
            "doctype": "Customer Branch",
            "docname": existing_branch.name,
            "parent_customer": existing_branch.customer,
            "type": "Customer Branch",
            "name": existing_branch.name,
            "customer": existing_branch.customer
        }

    return {"exists": False}


@frappe.whitelist(methods=["GET", "POST"])
@handle_api_errors
def get_default_billing_start_date(customer_id: str) -> Optional[Any]:
    customer = frappe.get_doc("Customer", customer_id)
    customer.check_permission("read")
    next_cycle_start = (
        add_days(getdate(customer.custom_last_billed_upto_date), 1)
        if customer.custom_last_billed_upto_date else None
    )

    customer_ids = [customer_id]
    child_customers = frappe.db.get_all("Customer", filters={"custom_parent_customer": customer_id}, fields=["name"])
    customer_ids.extend([c.name for c in child_customers])

    vehicles = frappe.get_all("Vehicle", filters={"custom_customer": ["in", customer_ids]}, fields=["name"])
    if not vehicles:
        return next_cycle_start

    invoice_filters = {
        "customer": ["in", customer_ids], "docstatus": ["in", [0, 1]],
        "is_return": 0, "custom_partial_invoice": 0,
        "custom_is_advance_payment": 0, "custom_billing_end_date": ["is", "set"],
    }
    company = customer.get("custom_billing_company")
    if company:
        invoice_filters["company"] = company
    latest_end = frappe.get_all(
        "Sales Invoice", filters=invoice_filters, pluck="custom_billing_end_date",
        order_by="custom_billing_end_date desc", limit=1,
    )
    if latest_end:
        generated_next = getdate(add_days(get_last_day(latest_end[0]), 1))
        return max(generated_next, getdate(next_cycle_start)) if next_cycle_start else generated_next

    earliest_date = None
    unbilled_vehicles = [
        v.name for v in vehicles
        if not frappe.db.get_value("Vehicle", v.name, "custom_last_billed_upto_date")
    ]
    if unbilled_vehicles:
        logs = frappe.db.get_all(
            "GPS Installation Status Log",
            filters={"vehicle": ["in", unbilled_vehicles], "event_type": "Installed"},
            fields=["event_date"],
            order_by="event_date asc",
            limit=1
        )
        if logs:
            earliest_date = getdate(logs[0].event_date)

    for v in vehicles:
        v_doc = frappe.get_doc("Vehicle", v.name)
        events = None
        for row in v_doc.get("custom_vehicle_item", []):
            if row.get("serial_no"):
                if events is None:
                    events = accessory_billing.invoiced_events(v.name)
                if (row.installation_job, row.serial_no) in events or not row.is_chargeable:
                    continue
                if row.date_of_installation:
                    installed = getdate(row.date_of_installation)
                    earliest_date = min(earliest_date, installed) if earliest_date else installed
                continue
            if (
                row.status == "Installed"
                and (row.get("date_of_installation") or row.date)
                and is_vehicle_item_chargeable(v_doc, row.item)
                and not cint(row.billed)
            ):
                if is_item_billed_in_other_submitted_invoice(v.name, row.item, include_drafts=True):
                    continue
                r_date = getdate(row.get("date_of_installation") or row.date)
                if not earliest_date or r_date < earliest_date:
                    earliest_date = r_date

    if earliest_date:
        return min(earliest_date, next_cycle_start) if next_cycle_start else earliest_date
    if next_cycle_start:
        return next_cycle_start

    earliest_creation = None
    for v in vehicles:
        v_creation = frappe.db.get_value("Vehicle", v.name, "creation")
        if v_creation:
            v_c_date = getdate(v_creation)
            if not earliest_creation or v_c_date < earliest_creation:
                earliest_creation = v_c_date

    return earliest_creation


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def process_automatic_billing(billing_date: str | date | None = None, customer: str | None = None):
    """
    Automatically processes billing for eligible customers based on frequency and billing cycle.
    """
    if billing_date:
        current_date = getdate(billing_date)
    else:
        current_date = getdate(today())

    has_ignore_cycle = frappe.db.has_column("Customer", "custom_ignore_billing_cycle")
    customer_fields = [
        "name",
        "custom_last_billed_upto_date",
        "custom_invoice_frequency_months",
    ]
    if has_ignore_cycle:
        customer_fields.append("custom_ignore_billing_cycle")

    customer_filters = {"disabled": 0}
    if customer:
        customer_filters["name"] = customer
    eligible_customers = frappe.get_all(
        "Customer",
        filters=customer_filters,
        fields=customer_fields,
    )

    for cust in eligible_customers:
        freq_months = int(cust.custom_invoice_frequency_months or 1)
        last_billed = cust.custom_last_billed_upto_date
        ignore_cycle = cust.get("custom_ignore_billing_cycle", 0) if has_ignore_cycle else 0

        if ignore_cycle:
            # ==========================================================
            # SCENARIO 2: Dynamic Anniversary Billing
            # ==========================================================
            if last_billed:
                cycle_start_date = add_days(getdate(last_billed), 1)
            else:
                default_start = get_default_billing_start_date(cust.name)
                if not default_start:
                    continue
                cycle_start_date = getdate(default_start)

            cycle_end_date = _calendar_cycle_end(cycle_start_date, freq_months)
            next_billing_date = add_days(cycle_end_date, 1)

            if current_date >= next_billing_date:
                try:
                    generate_customer_invoice(
                        customer_id=cust.name,
                        from_date=cycle_start_date,
                        to_date=cycle_end_date,
                    )
                    frappe.db.commit()
                except Exception:
                    frappe.db.rollback()
                    raise

        else:
            # ==========================================================
            # SCENARIO 1: Fixed Calendar Month Billing
            # ==========================================================
            triggers = {
                1: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
                2: [1, 3, 5, 7, 9, 11],
                3: [1, 4, 7, 10],
                4: [1, 5, 9],
                6: [1, 7],
                12: [1],
            }

            trigger_months = triggers.get(freq_months, [1])

            if current_date.month in trigger_months:
                first_day_current_month = getdate(f"{current_date.year}-{current_date.month:02d}-01")
                cycle_end_date = add_days(first_day_current_month, -1)

                if last_billed:
                    cycle_start_date = add_days(getdate(last_billed), 1)
                else:
                    cycle_start_date = add_months(first_day_current_month, -freq_months)

                if cycle_start_date <= cycle_end_date:
                    try:
                        response = generate_customer_invoice(
                            customer_id=cust.name,
                            from_date=cycle_start_date,
                            to_date=cycle_end_date,
                        )
                        frappe.db.commit()

                        if response and isinstance(response, dict) and response.get("status") == "success":
                            frappe.publish_realtime("doc_update", {"doctype": "Customer", "name": cust.name})

                    except Exception:
                        frappe.db.rollback()
                        raise



def update_customer_paid_billing_date(customer):
    frappe.db.sql("SELECT name FROM `tabCustomer` WHERE name = %s FOR UPDATE", (customer,))
    latest = frappe.db.sql("""
        SELECT MAX(COALESCE(custom_billing_end_date, custom_billing_to))
        FROM `tabSales Invoice`
        WHERE customer = %s AND docstatus = 1 AND status = 'Paid'
          AND outstanding_amount <= 0 AND COALESCE(is_return, 0) = 0
          AND COALESCE(custom_partial_invoice, 0) = 0
          AND COALESCE(custom_is_advance_payment, 0) = 0
    """, (customer,))[0][0]
    frappe.db.set_value("Customer", customer, "custom_last_billed_upto_date", latest, update_modified=False)


def refresh_paid_billing_flags(doc, method=None):
    invoice_names = set()
    if doc.doctype == "Sales Invoice":
        invoice_names.add(doc.name)
    elif doc.doctype == "Payment Ledger Entry":
        if doc.against_voucher_type == "Sales Invoice":
            invoice_names.add(doc.against_voucher_no)
    elif doc.doctype == "Payment Entry":
        invoice_names.update(
            row.reference_name for row in doc.get("references", [])
            if row.reference_doctype == "Sales Invoice" and row.reference_name
        )
    elif doc.doctype == "Journal Entry":
        invoice_names.update(
            row.reference_name for row in doc.get("accounts", [])
            if row.reference_type == "Sales Invoice" and row.reference_name
        )

    vehicles = set()
    customers = set()
    for invoice_name in sorted(invoice_names):
        invoice = frappe.get_doc("Sales Invoice", invoice_name)
        if invoice.customer:
            customers.add(invoice.customer)
        vehicles.update(get_sales_invoice_vehicles(invoice))
    for customer in sorted(customers):
        update_customer_paid_billing_date(customer)

    from fleet.custom_py.advance_outstanding import refresh_related_summaries

    refresh_related_summaries(invoice_names)
    for vehicle_name in sorted(vehicles):
        vehicle = frappe.get_doc("Vehicle", vehicle_name)
        paid_events = None
        for row in vehicle.get("custom_vehicle_item", []):
            if row.get("serial_no"):
                if paid_events is None:
                    paid_events = accessory_billing.invoiced_events(vehicle_name, paid_only=True)
                billed = (row.installation_job, row.serial_no) in paid_events
            else:
                billed = is_item_billed_in_other_submitted_invoice(vehicle_name, row.item, paid_only=True)
            frappe.db.set_value("Vehicle Item", row.name, "billed", int(billed), update_modified=False)
        _update_subscription_billed_status(vehicle_name)


def clear_installation_rate_codes(doc, method=None):
    previous = doc.get_doc_before_save()
    if previous and previous.docstatus != 0:
        return
    for item in doc.get("items") or []:
        label = (item.get("custom_billing_month_label") or "").strip().split("-")[0].strip().lower()
        month = next((n for n in range(1, 13) if label in (calendar.month_name[n].lower(), calendar.month_abbr[n].lower())), None)
        if month:
            item.custom_custom_biling_month = month
        if item.get("custom_is_installation"):
            item.custom_rate_code = ""
