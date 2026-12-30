import json

import frappe


def execute():
	field = frappe.db.get_value("Custom Field", {"dt": "Item", "fieldname": "custom_model"})
	if field:
		frappe.delete_doc("Custom Field", field, ignore_permissions=True)
	for setter in frappe.get_all("Property Setter", filters={"doc_type": "Item", "property": "field_order"}, fields=["name", "value"]):
		order = json.loads(setter.value or "[]")
		if "custom_model" in order:
			frappe.db.set_value("Property Setter", setter.name, "value", json.dumps([field for field in order if field != "custom_model"]))
	frappe.clear_cache(doctype="Item")
