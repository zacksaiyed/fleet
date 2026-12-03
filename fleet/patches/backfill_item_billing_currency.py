import frappe

from fleet.patches.schema import ensure_custom_fields


def execute():
    ensure_custom_fields()
    frappe.db.sql("""
        UPDATE `tabItem`
        SET custom_default_billing_currency = 'ZMW'
        WHERE COALESCE(custom_default_billing_currency, '') = ''
    """)
