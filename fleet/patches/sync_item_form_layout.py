import json
from pathlib import Path

import frappe
from frappe.modules.utils import sync_customizations_for_doctype


def execute():
    folder = Path(frappe.get_app_path("fleet", "fleet", "custom"))
    data = json.loads((folder / "item.json").read_text())
    sync_customizations_for_doctype(data, str(folder), "item.json")
    frappe.clear_cache(doctype="Item")
