"""Preserve system subscription defaults in each enabled Item Group rule."""

import frappe

from fleet.custom_py.subscription_rates import RATE_FIELDS


def execute():
    frappe.reload_doc("fleet", "doctype", "item_type_billing_rule")
    frappe.reload_doc("fleet", "doctype", "fleet_billing_settings")
    settings = frappe.get_doc("Fleet Billing Settings")
    for row in settings.get("item_type_billing_rules", []):
        if not row.subscription_charge:
            continue
        if any(row.get(field) for field in RATE_FIELDS):
            continue
        for field in RATE_FIELDS:
            row.db_set(field, settings.get(field) or 0, update_modified=False)
    frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
