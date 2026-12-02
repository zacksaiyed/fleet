import frappe


def execute():
	for doctype in ("Customer Component Price", "Customer Component Price History"):
		customer_field = "parent" if doctype == "Customer Component Price" else "customer"
		rows = frappe.get_all(doctype, filters={"price_currency": ["is", "not set"]}, fields=["name", customer_field])
		for row in rows:
			customer = row.get(customer_field)
			if not customer or not frappe.db.exists("Customer", customer):
				continue
			mode, parent, company = frappe.db.get_value(
				"Customer", customer, ["custom_billing_currency", "custom_parent_customer", "custom_billing_company"]
			)
			if not mode and parent:
				mode = frappe.db.get_value("Customer", parent, "custom_billing_currency")
			if mode == "USD":
				currency = "USD"
			elif mode == "LOCAL":
				company = company or frappe.defaults.get_global_default("company")
				currency = frappe.db.get_value("Company", company, "default_currency") if company else None
			else:
				currency = None
			if currency:
				frappe.db.set_value(doctype, row.name, "price_currency", currency, update_modified=False)
