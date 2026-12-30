"""Separate subscription prices from Item Group charge flags."""

import frappe

from fleet.custom_py.subscription_rates import RATE_FIELDS


def execute():
    frappe.reload_doc("fleet", "doctype", "customer_subscription_rate")
    frappe.reload_doc("fleet", "doctype", "item_type_billing_rule")
    frappe.reload_doc("fleet", "doctype", "fleet_billing_settings")
    settings = frappe.get_doc("Fleet Billing Settings")
    existing = {row.item_group for row in settings.get("subscription_rates", [])}
    for rule in settings.get("item_type_billing_rules", []):
        group = frappe.db.get_value("Item Group", rule.item_type,
            ["custom_is_installation", "custom_is_subscription"], as_dict=True)
        if not group:
            continue
        if group.custom_is_subscription and rule.item_type not in existing:
            row = settings.append("subscription_rates", {
                "item_group": rule.item_type,
                **{field: rule.get(field) or 0 for field in RATE_FIELDS},
            })
            row.db_insert()
            existing.add(rule.item_type)
        rule.db_set("installation_charge", group.custom_is_installation, update_modified=False)
        rule.db_set("subscription_charge", group.custom_is_subscription, update_modified=False)
    frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
