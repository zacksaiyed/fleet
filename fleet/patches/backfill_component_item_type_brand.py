import frappe


def execute():
	frappe.db.sql("""
		UPDATE `tabCustomer Component Price` AS price
		INNER JOIN `tabItem Model` AS model ON model.name = price.model
		SET price.item_type = model.item_type, price.brand = model.brand
		WHERE NOT (price.item_type <=> model.item_type AND price.brand <=> model.brand)
	""")
