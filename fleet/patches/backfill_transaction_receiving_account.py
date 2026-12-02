import frappe


def execute():
    frappe.reload_doc("fleet", "doctype", "payment_transaction_details")
    frappe.db.sql("""
        UPDATE `tabPayment Transaction Details`
        SET receiving_account = (
            SELECT receiving_account FROM `tabPayment Transaction Upload`
            WHERE name = `tabPayment Transaction Details`.parent
        )
        WHERE parenttype = 'Payment Transaction Upload'
          AND parentfield = 'payment_entries'
          AND COALESCE(receiving_account, '') = ''
    """)
