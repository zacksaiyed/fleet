"""Remove Item Group price inputs after switching component defaults to ERPNext."""

import frappe


def execute():
    for name in ("customer_component_price", "customer_component_price_history"):
        frappe.reload_doc("fleet", "doctype", name)
    # Existing component rates remain agreed rates, including historical zero prices.
    for fieldname in ("custom_billing_price", "custom_price_currency"):
        name = frappe.db.get_value("Custom Field", {"dt": "Item Group", "fieldname": fieldname}, "name")
        if name:
            frappe.delete_doc("Custom Field", name)
    for fieldname in ("custom_default_billing_price", "custom_default_billing_currency"):
        name = frappe.db.get_value("Custom Field", {"dt": "Item", "fieldname": fieldname}, "name")
        if name:
            frappe.db.set_value("Custom Field", name, {"hidden": 1, "read_only": 1, "fetch_from": ""})
    frappe.clear_cache(doctype="Item Group")
    frappe.clear_cache(doctype="Item")
