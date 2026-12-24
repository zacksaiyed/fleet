"""Install the vehicle references used by proforma Sales Orders."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    path = frappe.get_app_path("fleet", "fleet", "custom", "sales_order_item.json")
    fields = frappe.get_file_json(path)["custom_fields"]
    create_custom_fields({"Sales Order Item": fields}, update=True)
