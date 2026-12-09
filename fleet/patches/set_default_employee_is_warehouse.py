import frappe


def execute():
    if frappe.db.has_column("Employee", "custom_is_warehouse"):
        frappe.db.sql("""
            UPDATE `tabEmployee`
            SET custom_is_warehouse = 1
        """)