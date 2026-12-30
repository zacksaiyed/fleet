import json
from pathlib import Path

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    path = Path(frappe.get_app_path("fleet", "fleet", "custom", "company.json"))
    data = json.loads(path.read_text())
    fields = [field for field in data["custom_fields"] if field["fieldname"] == "custom_default_store_warehouse"]
    create_custom_fields({"Company": fields}, update=True)
    frappe.clear_cache(doctype="Company")
