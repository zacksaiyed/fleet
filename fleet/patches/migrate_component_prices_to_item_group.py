"""Move component pricing to Item Group while preserving legacy price records."""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import flt, getdate



def execute():
    brands = {row.name: row for row in frappe.get_all(
        "Brand", fields=["name", "custom_item_type", "custom_billing_price", "custom_price_currency"]
    )}
    changes = []
    for doctype, customer_field, rate_field in (
        ("Customer Component Price", "parent", "customer_price"),
        ("Customer Component Price History", "customer", "rate"),
    ):
        grouped = defaultdict(list)
        filters = {"is_legacy_brand_rate": 0} if doctype == "Customer Component Price History" else {}
        for row in frappe.get_all(doctype, filters=filters, fields=[
            "name", customer_field, "brand", "item_group", rate_field,
            "price_currency", "effective_from", "effective_to",
        ]):
            group = row.item_group or (brands.get(row.brand) or {}).get("custom_item_type")
            if not group:
                frappe.throw(_("Set the Item Type on Brand {0} before migrating component price {1}.").format(row.brand, row.name))
            grouped[(row.get(customer_field), group)].append(row)
            changes.append((doctype, row.name, group))
        for (customer, group), rows in grouped.items():
            assert_compatible_prices(rows, rate_field, customer, group, doctype)
    for doctype, name, group in changes:
        frappe.db.set_value(doctype, name, "item_group", group, update_modified=False)
    frappe.clear_cache()


def assert_compatible_prices(rows, rate_field, customer, group, doctype):
    for index, row in enumerate(rows):
        for previous in rows[:index]:
            # Revisions of the same legacy key retain their existing precedence.
            if doctype == "Customer Component Price History" and row.brand and row.brand == previous.brand:
                continue
            start = max(getdate(row.effective_from) if row.effective_from else date.min,
                        getdate(previous.effective_from) if previous.effective_from else date.min)
            end = min(getdate(row.effective_to) if row.effective_to else date.max,
                      getdate(previous.effective_to) if previous.effective_to else date.max)
            if start <= end and (flt(row.get(rate_field)) != flt(previous.get(rate_field))
                                 or (flt(row.get(rate_field)) and row.price_currency != previous.price_currency)):
                frappe.throw(_("Conflicting prices for customer {0}, Item Group {1}: {2} and {3}. Use matching prices or non-overlapping effective dates before migration.").format(
                    customer, group, previous.name, row.name))
