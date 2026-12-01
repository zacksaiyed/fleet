import frappe

BLACK_COMPANY = "Track and Trace Zambia LTD (Black)"


def execute():
    if not frappe.db.has_column("Customer", "custom_billing_company") or not frappe.db.has_column(
        "Customer", "custom_customer_classification"
    ):
        return

    has_vat_col = frappe.db.has_column("Customer", "custom_vat_applicable")

    if has_vat_col:
        frappe.db.sql(
            """
            UPDATE `tabCustomer`
            SET
                custom_customer_classification = %s,
                custom_billing_company = %s,
                custom_vat_applicable = 0
            """,
            (BLACK_COMPANY, BLACK_COMPANY),
        )
    else:
        frappe.db.sql(
            """
            UPDATE `tabCustomer`
            SET
                custom_customer_classification = %s,
                custom_billing_company = %s
            """,
            (BLACK_COMPANY, BLACK_COMPANY),
        )

    frappe.db.commit()
