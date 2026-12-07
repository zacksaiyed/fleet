import frappe


def execute():
    updates = []

    if frappe.db.has_column("Employee", "custom_show_in_support_dashboard_chat"):
        updates.append("custom_show_in_support_dashboard_chat = 1")

    if frappe.db.has_column("Employee", "custom_show_in_technician_activity"):
        updates.append("custom_show_in_technician_activity = 1")

    if updates:
        frappe.db.sql(f"""
            UPDATE `tabEmployee`
            SET {', '.join(updates)}
        """)