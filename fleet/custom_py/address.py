import frappe


def sync_customer_email_2(doc, method=None):
    email = (doc.email_id or "").strip()
    if not email:
        return

    customers = {row.link_name for row in doc.links if row.link_doctype == "Customer" and row.link_name}
    for customer in customers:
        if frappe.db.get_value("Customer", customer, "custom_email_2") == email:
            continue
        frappe.get_doc("Customer", customer).check_permission("write")
        frappe.db.set_value("Customer", customer, "custom_email_2", email)
