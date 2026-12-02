import frappe


def execute():
	name = frappe.db.get_value(
		"Custom Field", {"dt": "Customer", "fieldname": "custom_column_break_vpdnh"}
	)
	if name:
		frappe.delete_doc("Custom Field", name, ignore_permissions=True)
	frappe.clear_cache(doctype="Customer")
