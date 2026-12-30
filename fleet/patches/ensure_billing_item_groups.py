"""Create missing Fleet Item Groups without changing site-specific defaults."""

import frappe


BILLING_ITEM_GROUPS = ("All Item Groups", "GPS Device", "Fuel Sensor", "SIM", "Temperature", "DASHCAM")


def execute():
    for name in BILLING_ITEM_GROUPS:
        if frappe.db.exists("Item Group", name):
            continue
        frappe.get_doc({
            "doctype": "Item Group", "item_group_name": name,
            "parent_item_group": None if name == "All Item Groups" else "All Item Groups",
            "is_group": int(name == "All Item Groups"),
        }).insert(ignore_permissions=True)
