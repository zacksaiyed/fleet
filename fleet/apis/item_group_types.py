import frappe


def get_item_group_types():
	groups = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="name")
	icons = {row.name: row.icon for row in frappe.get_all("Item Type", fields=["name", "icon"])}
	return [frappe._dict(item_type=name, icon=icons.get(name) or "") for name in groups]
