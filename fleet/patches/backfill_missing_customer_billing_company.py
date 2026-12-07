import frappe

from fleet.custom_py.customer_custom import BLACK_COMPANY, WHITE_COMPANY


def execute():
    if not frappe.db.has_column("Customer", "custom_billing_company"):
        frappe.throw(frappe._("Sync Customer custom fields before running this patch."))
    companies = set(frappe.get_all("Company", pluck="name"))
    default_company = frappe.defaults.get_global_default("company")
    aliases = {"White": WHITE_COMPANY, "Black": BLACK_COMPANY}
    customers = frappe.get_all(
        "Customer",
        filters={"custom_billing_company": ["is", "not set"]},
        fields=["name", "custom_customer_classification"],
    )
    for customer in customers:
        classification = customer.custom_customer_classification
        company = aliases.get(classification, classification) or default_company
        if company not in companies:
            frappe.throw(
                frappe._("Set a valid Billing Company for Customer {0} before running this patch.").format(
                    customer.name
                )
            )
        frappe.db.set_value("Customer", customer.name, "custom_billing_company", company)
