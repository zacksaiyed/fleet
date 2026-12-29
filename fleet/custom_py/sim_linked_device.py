"""Validate the device Item Group selected for a SIM."""

import frappe
from frappe import _


def validate_linked_device(doc, method=None):
    if doc.get("custom_item_type") == "SIM" and doc.get("custom_sim_type") != "IOT":
        doc.custom_linked_device = None
        return
    group = doc.get("custom_linked_device")
    if not group:
        return
    if doc.get("custom_item_type") != "SIM":
        frappe.throw(_("Linked Device is available only for SIM items."))
    if not frappe.db.exists("Item Group", {
        "name": group, "custom_is_installation": 1, "custom_is_subscription": 1,
    }):
        frappe.throw(_("Linked Device must be an Item Group with Is Installation and Is Subscription enabled."))
