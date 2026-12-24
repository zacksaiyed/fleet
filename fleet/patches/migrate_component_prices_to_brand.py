"""Move component price keys to Brand without choosing between conflicting prices."""

from collections import defaultdict
from datetime import date

import frappe
from frappe import _
from frappe.utils import flt, getdate

from fleet.patches.schema import ensure_custom_fields


def execute():
    ensure_custom_fields()
    models = {row.name: row for row in frappe.get_all(
        "Item Model", fields=["name", "brand", "price", "price_currency"]
    )}
    changes = []
    for doctype, customer_field, rate_field in (
        ("Customer Component Price", "parent", "customer_price"),
        ("Customer Component Price History", "customer", "rate"),
    ):
        rows = frappe.get_all(doctype, fields=[
            "name", customer_field, "model", "brand", rate_field,
            "price_currency", "effective_from", "effective_to",
        ])
        grouped = defaultdict(list)
        for row in rows:
            brand = row.brand or (models.get(row.model) or {}).get("brand")
            if not brand:
                frappe.throw(_("Set a brand for legacy component price {0} before migration.").format(row.name))
            grouped[(row.get(customer_field), brand)].append(row)
            if row.brand != brand:
                changes.append((doctype, row.name, brand))
        for (customer, brand), prices in grouped.items():
            assert_compatible_prices(prices, rate_field, customer, brand, doctype)
    for doctype, name, brand in changes:
        frappe.db.set_value(doctype, name, "brand", brand, update_modified=False)
    _seed_brand_defaults(models.values())
    frappe.db.sql("""
        UPDATE `tabItem` item JOIN `tabBrand` brand ON brand.name = item.brand
        SET item.custom_default_billing_price = brand.custom_billing_price,
            item.custom_default_billing_currency = brand.custom_price_currency
        WHERE COALESCE(brand.custom_billing_price, 0) > 0
    """)
    frappe.clear_cache(doctype="Brand")
    frappe.clear_cache(doctype="Customer")


def assert_compatible_prices(rows, rate_field, customer, brand, doctype):
    for index, row in enumerate(rows):
        for previous in rows[:index]:
            if doctype == "Customer Component Price History" and previous.model == row.model:
                continue
            start = max(getdate(row.effective_from) if row.effective_from else date.min,
                        getdate(previous.effective_from) if previous.effective_from else date.min)
            end = min(getdate(row.effective_to) if row.effective_to else date.max,
                      getdate(previous.effective_to) if previous.effective_to else date.max)
            if start <= end and (
                flt(row.get(rate_field)) != flt(previous.get(rate_field))
                or (flt(row.get(rate_field)) and row.price_currency != previous.price_currency)
            ):
                frappe.throw(_(
                    "Conflicting prices for customer {0}, brand {1}: {2} and {3}. "
                    "Set one brand price or non-overlapping effective dates before migration."
                ).format(customer, brand, previous.name, row.name))


def _seed_brand_defaults(models):
    prices = defaultdict(set)
    for model in models:
        if model.brand:
            prices[model.brand].add((flt(model.price), model.price_currency or "ZMW"))
    for brand, rates in prices.items():
        current = frappe.db.get_value("Brand", brand, "custom_billing_price")
        if current:
            continue
        if len(rates) != 1:
            print(f"Set Default Billing Price and Currency on Brand {brand}: model prices differ.")
            continue
        price, currency = next(iter(rates))
        frappe.db.set_value("Brand", brand, {
            "custom_billing_price": price, "custom_price_currency": currency,
        }, update_modified=False)
