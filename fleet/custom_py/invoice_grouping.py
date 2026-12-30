"""Group Fleet invoice charges by installed device combination."""

from typing import Any, Dict, List

import frappe
from frappe.utils import today


def group_billing_items(
    billing_items: List[Dict[str, Any]],
    customer_modes: Dict[str, str],
) -> Dict[tuple, Dict[str, Any]]:
    """
    Group charges by customer, branch, currency and classification, separating DASHCAM.
    """
    grouped_invoices = {}
    primary_groups = {}
    for item in billing_items:
        v_cust_id = item["v_customer_id"]
        v_br = item["v_branch"]
        tp = item["tpin"]
        inv_curr_mode = item["inv_currency_mode"]
        inv_curr = item["inv_currency"]
        inv_veh_group = item["inv_vehicle_group"]

        mode = customer_modes.get(v_cust_id, "Per Customer")
        branch_key = v_br if (mode == "Per Branch" and v_br) else None
        from fleet.custom_py.device_sim import get_device_group, get_primary_device_group, get_sim_billing_group

        item_group = get_device_group(item["invoice_item"].get("item_code"))
        vehicle = item["invoice_item"].get("custom_vehicle")
        month = item["invoice_item"].get("custom_billing_month") or item.get("billing_date") or today()
        vehicle_key = (vehicle, str(month))
        if vehicle and vehicle_key not in primary_groups:
            primary_groups[vehicle_key] = get_primary_device_group(frappe.get_doc("Vehicle", vehicle), month)
        primary = primary_groups.get(vehicle_key)
        if vehicle and (item_group or "").casefold() == "sim":
            item_group = get_sim_billing_group(item["invoice_item"].get("item_code"),
                                             frappe.get_doc("Vehicle", vehicle), month)
        device_group = "DASHCAM" if "dashcam" in (
            (item_group or "").strip().casefold(), (primary or "").casefold()
        ) else "Other"
        key = (v_cust_id, branch_key, inv_curr_mode, inv_curr, inv_veh_group, device_group)

        if key not in grouped_invoices:
            grouped_invoices[key] = {
                "customer": v_cust_id,
                "branch": branch_key,
                "tpin": tp,
                "currency_mode": inv_curr_mode,
                "currency_type": inv_curr,
                "vehicle_group": inv_veh_group,
                "items": [],
                "vehicle_classifications": set(),
            }
        grouped_invoices[key]["items"].append(item["invoice_item"])
        if item.get("vehicle_classification"):
            grouped_invoices[key]["vehicle_classifications"].add(item["vehicle_classification"])

    return dict(sorted(grouped_invoices.items(), key=lambda entry: entry[0][-1] == "DASHCAM"))
