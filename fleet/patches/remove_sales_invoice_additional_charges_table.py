import frappe


def execute():
    for field_name in (
        "Sales Invoice-custom_additional_charges",
        "Sales Invoice-custom_section_break_t0zpi",
    ):
        if frappe.db.exists("Custom Field", field_name):
            frappe.delete_doc("Custom Field", field_name, force=1, ignore_permissions=True)
