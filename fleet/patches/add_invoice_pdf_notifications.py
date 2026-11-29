import json
from pathlib import Path

import frappe


def execute():
    path = Path(frappe.get_app_path("fleet", "fixtures", "notification.json"))
    for data in json.loads(path.read_text()):
        if not frappe.db.exists("Notification", data["name"]):
            frappe.get_doc(data).insert(ignore_permissions=True)
