import frappe

from fleet.patches.schema import ensure_custom_fields


def execute():
	ensure_custom_fields()
	root_group = frappe.db.get_value(
		"Item Group", {"parent_item_group": ("is", "not set"), "is_group": 1}, "name"
	)
	if not root_group:
		root_group = frappe.get_doc({
			"doctype": "Item Group",
			"item_group_name": "All Item Groups",
			"is_group": 1,
		}).insert(ignore_permissions=True).name
	for name, icon in (("Temperature", "tool"), ("Fuel Sensor", "kanban"), ("SIM", "month-view"), ("GPS Device", "map")):
		if not frappe.db.exists("Item Type", name):
			frappe.get_doc({"doctype": "Item Type", "name": name, "icon": icon}).insert(ignore_permissions=True)
	for item_type in frappe.get_all("Item Type", fields=["name"]):
		group = item_type.name
		if not frappe.db.exists("Item Group", group):
			frappe.get_doc({
				"doctype": "Item Group",
				"item_group_name": group,
				"parent_item_group": root_group,
				"is_group": 0,
			}).insert(ignore_permissions=True)
		if frappe.db.get_value("Item Group", group, "is_group"):
			frappe.throw(f"Item Type {item_type.name} must use a non-group Item Group: {group}")
		frappe.db.sql(
			"""UPDATE `tabItem` SET item_group = %s
			WHERE custom_item_type = %s AND COALESCE(item_group, '') != %s""",
			(group, item_type.name, group),
		)
