import frappe


def execute():
    # Existing model prices are in ZMW; preserve their numeric amounts.
    frappe.db.sql("""
        UPDATE `tabItem Model`
        SET price_currency = 'ZMW'
        WHERE COALESCE(price_currency, '') = ''
    """)
    frappe.db.sql("""
        UPDATE `tabCustomer Component Price` AS component
        INNER JOIN `tabItem Model` AS model ON model.name = component.model
        SET component.default_price_currency = model.price_currency
    """)
