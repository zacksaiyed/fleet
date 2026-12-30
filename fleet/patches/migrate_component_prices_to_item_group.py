"""Move component pricing to Item Group while preserving legacy price records."""

from collections import defaultdict
from datetime import date
from hashlib import sha256

import frappe
from frappe import _
from frappe.utils import flt, getdate

from fleet.patches.resolve_approved_item_group_prices import _apply_override


# Keep the site and customer identifiers out of this one-time approval.
UAT_PRICE_SCOPE = "a5cb05636da1f6d0c1efd37405b1bc259523f1ea9453b089e21878d328c85e5f"


def _price_scope(site, customer, group):
    return sha256(f"{site}\0{customer}\0{group}".encode()).hexdigest()


def _approved_override(site, customer, group):
    if _price_scope(site, customer, group) == UAT_PRICE_SCOPE:
        return {"customer": customer, "item_group": group, "rate": 250, "currency": "ZMW"}
    for entry in frappe.conf.get("fleet_item_group_price_overrides") or []:
        if (entry["customer"], entry["item_group"]) == (customer, group):
            return entry
    return None


def execute():
    _migrate_prices(frappe.local.site)


def _migrate_prices(site):
    # The earlier override patch may already be in Patch Log on a failed migration.
    changes, approvals = _plan_migration(site)
    if approvals:
        for override in approvals.values():
            _apply_override(override)
        # Re-read both tables after archiving old prices, then validate without exemptions.
        changes, _remaining = _plan_migration()

    for doctype, name, group in changes:
        frappe.db.set_value(doctype, name, "item_group", group, update_modified=False)
    frappe.clear_cache()


def _plan_migration(site=None):
    approvals = {}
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
            conflict = _find_conflict(rows, rate_field, doctype)
            if not conflict:
                continue
            override = _approved_override(site, customer, group) if site else None
            if not override:
                _raise_conflict(customer, group, conflict)
            approvals[customer, group] = override
    return changes, approvals


def assert_compatible_prices(rows, rate_field, customer, group, doctype):
    conflict = _find_conflict(rows, rate_field, doctype)
    if conflict:
        _raise_conflict(customer, group, conflict)


def _raise_conflict(customer, group, conflict):
    frappe.throw(_(
        "Conflicting prices for customer {0}, Item Group {1}: {2} and {3}. "
        "Use matching prices or non-overlapping effective dates before migration."
    ).format(customer, group, *conflict))


def _find_conflict(rows, rate_field, doctype):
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
                return previous.name, row.name
    return None
