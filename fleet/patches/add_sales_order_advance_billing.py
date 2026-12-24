"""Install advance proforma fields and explicit subscription period dates."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    for doctype in ("Sales Order", "Sales Order Item", "Sales Invoice", "Sales Invoice Item"):
        filename = frappe.scrub(doctype) + ".json"
        data = frappe.get_file_json(frappe.get_app_path("fleet", "fleet", "custom", filename))
        fields = data["custom_fields"]
        if doctype == "Sales Invoice":
            fields = [field for field in fields if field["fieldname"] == "custom_advance_months"]
        create_custom_fields({doctype: fields}, update=True)
