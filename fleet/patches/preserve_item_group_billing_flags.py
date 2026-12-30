"""Move Frappe 15 billing switches before syncing the new Item Group defaults."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


FLAGS = {
    "custom_is_installation": "installation_charge",
    "custom_is_subscription": "subscription_charge",
}


def execute():
    # Existing columns may already contain intentional site-specific overrides.
    missing = {field: source for field, source in FLAGS.items() if not frappe.db.has_column("Item Group", field)}
    if not missing:
        return

    path = frappe.get_app_path("fleet", "fleet", "custom", "item_group.json")
    fields = frappe.get_file_json(path)["custom_fields"]
    create_custom_fields({"Item Group": [field for field in fields if field["fieldname"] in missing]})
    rules = frappe.get_all(
        "Item Type Billing Rule",
        filters={"parenttype": "Fleet Billing Settings", "parentfield": "item_type_billing_rules"},
        fields=["item_type", *missing.values()],
    )
    for rule in rules:
        if rule.item_type:
            frappe.db.set_value(
                "Item Group",
                {"name": rule.item_type, "is_group": 0},
                {field: rule[source] for field, source in missing.items()},
                update_modified=False,
            )
