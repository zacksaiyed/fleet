import frappe


def execute():
    """Remove the retired Customer VAT checkbox from existing sites."""
    name = frappe.db.get_value(
        "Custom Field", {"dt": "Customer", "fieldname": "custom_vat_applicable"}
    )
    frappe.db.set_value(
        "Custom Field",
        {"dt": "Customer", "insert_after": "custom_vat_applicable"},
        "insert_after",
        "custom_column_break_syxin",
    )
    if name:
        frappe.delete_doc("Custom Field", name, ignore_permissions=True)
    frappe.clear_cache(doctype="Customer")
