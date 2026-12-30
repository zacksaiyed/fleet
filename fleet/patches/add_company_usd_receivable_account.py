import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    path = frappe.get_app_path("fleet", "fleet", "custom", "company.json")
    fields = frappe.get_file_json(path)["custom_fields"]
    field = next(field for field in fields if field["fieldname"] == "custom_default_usd_receivable_account")
    create_custom_fields({"Company": [field]}, update=True)
