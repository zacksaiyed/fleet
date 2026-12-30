"""Move legacy customer subscription rates into Item Group rows."""

import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from fleet.custom_py.subscription_rates import LEGACY_FIELDS, seed_customer_rates


def execute():
    frappe.reload_doc("fleet", "doctype", "customer_subscription_rate")
    frappe.reload_doc("fleet", "doctype", "billing_subscription_rate")
    groups_data = frappe.get_file_json(frappe.get_app_path("fleet", "fleet", "custom", "item_group.json"))
    create_custom_fields({"Item Group": groups_data["custom_fields"]}, update=True)
    data = frappe.get_file_json(frappe.get_app_path("fleet", "fleet", "custom", "customer.json"))
    names = {"custom_subscription_rates", "custom_section_break_blb58", "custom_column_break_ft8xh", *LEGACY_FIELDS}
    create_custom_fields({"Customer": [field for field in data["custom_fields"]
                                     if field["fieldname"] in names]}, update=True)
    order = frappe.db.get_value("Property Setter", {
        "doc_type": "Customer", "property": "field_order", "doctype_or_field": "DocType",
    }, ["name", "value"], as_dict=True)
    if order:
        fields = json.loads(order.value)
        if "custom_subscription_rates" not in fields:
            index = fields.index("custom_section_break_blb58") + 1 if "custom_section_break_blb58" in fields else len(fields)
            fields.insert(index, "custom_subscription_rates")
            frappe.db.set_value("Property Setter", order.name, "value", json.dumps(fields))
            frappe.clear_cache(doctype="Customer")
    groups = frappe.get_all("Item Group", filters={"is_group": 0, "custom_is_subscription": 1}, pluck="name")
    if not groups:
        return
    customers = frappe.get_all("Customer", or_filters={field: ["!=", 0] for field in LEGACY_FIELDS}, pluck="name")
    for name in customers:
        seed_customer_rates(frappe.get_doc("Customer", name), groups)
