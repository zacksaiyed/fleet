"""Keep cross-currency order references separate from standard same-currency links."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    data = frappe.get_file_json(frappe.get_app_path("fleet", "fleet", "custom", "sales_invoice_item.json"))
    names = {"custom_advance_sales_order", "custom_advance_so_detail"}
    create_custom_fields({"Sales Invoice Item": [field for field in data["custom_fields"]
                                                if field["fieldname"] in names]}, update=True)
