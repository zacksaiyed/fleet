import re

import frappe
from frappe.model.naming import make_autoname
from frappe.utils import nowdate


def autoname_sales_invoice(doc, method=None):
    customer = frappe.db.get_value(
        "Customer", doc.customer,
        ["customer_name", "custom_parent_customer"], as_dict=True,
    ) if doc.customer else None
    parts = ["ACC-SLIN"]
    if customer:
        parts.append(_clean_slug(customer.customer_name))
        if customer.custom_parent_customer:
            parent_name = frappe.db.get_value(
                "Customer", customer.custom_parent_customer, "customer_name"
            )
            parts.append(_clean_slug(parent_name))
    else:
        parts.append("SYSTEM")
    parts.append(nowdate())
    doc.name = make_autoname("-".join(parts) + "-.#####")


def _clean_slug(value):
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", str(value or "")).strip("-").upper()
    return cleaned[:25] or "UNKNOWN"
