"""Resolve installation and subscription switches from Fleet Billing Settings."""

import frappe
from frappe.utils import cint

from fleet.custom_py.accessory_units import SERIES


def is_item_charge_enabled(item: str, charge: str) -> bool:
    item_type = frappe.get_cached_value("Item", item, "custom_item_type") if item else None
    return is_type_charge_enabled(item_type, charge)


def is_type_charge_enabled(item_type: str | None, charge: str) -> bool:
    if not item_type or charge not in ("installation", "subscription"):
        return False
    if charge == "subscription" and item_type in SERIES:
        return False
    settings = frappe.get_cached_doc("Fleet Billing Settings")
    for row in settings.get("item_type_billing_rules", []):
        if (row.item_type or "").casefold() == item_type.casefold():
            return bool(cint(row.get(charge + "_charge")))
    return False
