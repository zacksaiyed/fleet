import json

import frappe


def execute():
	fieldname = "custom_is_lumpsum_amount_item"
	field = frappe.db.get_value("Custom Field", {"dt": "Item", "fieldname": fieldname})
	if field:
		frappe.delete_doc("Custom Field", field, ignore_permissions=True)
	for row in frappe.get_all("Custom Field", filters={"dt": "Item", "insert_after": fieldname}, pluck="name"):
		frappe.db.set_value("Custom Field", row, "insert_after", "image")
	for setter in frappe.get_all("Property Setter", filters={"doc_type": "Item", "property": "field_order"}, fields=["name", "value"]):
		order = json.loads(setter.value or "[]")
		if fieldname in order:
			frappe.db.set_value("Property Setter", setter.name, "value", json.dumps([name for name in order if name != fieldname]))
	frappe.clear_cache(doctype="Item")
