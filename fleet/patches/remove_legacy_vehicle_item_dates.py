import json

import frappe


def execute():
    fields = {
        "custom_installation_date": "date_of_installation",
        "custom_removal_date": "date_of_removal",
    }
    for old, current in fields.items():
        if not frappe.db.has_column("Vehicle Item", old):
            continue
        rows = frappe.get_all(
            "Vehicle Item",
            filters={old: ["is", "set"]},
            fields=["name", "parent", "item", old, current],
        )
        for row in rows:
            if not row.get(current):
                frappe.db.set_value("Vehicle Item", row.name, current, row.get(old), update_modified=False)
            elif row.get(current) != row.get(old):
                frappe.get_doc("Vehicle", row.parent).add_comment(
                    "Info",
                    f"Legacy date migration for item {row.item}: {old} was {row.get(old)}. "
                    f"The canonical {current} value is {row.get(current)}.",
                )

    for setter in frappe.get_all(
        "Property Setter", filters={"doc_type": "Vehicle Item", "property": "field_order"},
        fields=["name", "value"],
    ):
        order = json.loads(setter.value)
        order = list(dict.fromkeys(fields.get(name, name) for name in order))
        frappe.db.set_value("Property Setter", setter.name, "value", json.dumps(order))

    for old in fields:
        name = frappe.db.get_value("Custom Field", {"dt": "Vehicle Item", "fieldname": old}, "name")
        if name:
            frappe.delete_doc("Custom Field", name, ignore_permissions=True)
    frappe.clear_cache(doctype="Vehicle Item")
    frappe.clear_cache(doctype="Vehicle")
