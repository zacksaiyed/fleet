"""Create Fleet Item Groups before legacy Item Type and component-price migrations."""

import frappe


def execute():
    path = frappe.get_app_path("fleet", "fixtures", "item_group.json")
    for definition in frappe.get_file_json(path):
        if frappe.db.exists("Item Group", definition["name"]):
            continue
        # Warehouse/account defaults remain site-specific during preflight creation.
        frappe.get_doc({
            "doctype": "Item Group", "item_group_name": definition["item_group_name"],
            "parent_item_group": definition.get("parent_item_group"),
            "is_group": int(definition["is_group"]),
        }).insert(ignore_permissions=True)
