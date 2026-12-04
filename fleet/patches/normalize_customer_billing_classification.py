import frappe

from fleet.custom_py.customer_custom import BLACK_COMPANY, WHITE_COMPANY
from fleet.patches.schema import ensure_custom_fields


def execute():
    ensure_custom_fields()
    for old_value, company in (("Black", BLACK_COMPANY), ("White", WHITE_COMPANY)):
        frappe.db.sql(
            """UPDATE `tabCustomer`
            SET custom_customer_classification = %s,
                custom_billing_company = CASE
                    WHEN COALESCE(custom_billing_company, '') = '' THEN %s
                    ELSE custom_billing_company END
            WHERE custom_customer_classification = %s""",
            (company, company, old_value),
        )
