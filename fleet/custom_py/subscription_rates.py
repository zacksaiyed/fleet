"""Customer subscription rates scoped to subscription-enabled Item Groups."""

from math import isfinite

import frappe
from frappe import _
from frappe.utils import flt, getdate, today


RATE_FIELDS = ("local1", "local0", "usd1", "usd0")
LEGACY_FIELDS = ("custom_local1", "custom_local0", "custom_usd_1", "custom_usd_0")
HISTORY_FIELDS = ("local_1", "local_0", "usd_1", "usd_0")


def get_default_group_rate(item_group, field):
    settings = frappe.get_cached_doc("Fleet Billing Settings")
    for row in settings.get("subscription_rates", []):
        if row.item_group == item_group:
            return flt(row.get(field))
    return flt(settings.get(field))


def has_default_group_rate(item_group):
    settings = frappe.get_cached_doc("Fleet Billing Settings")
    return any(row.item_group == item_group for row in settings.get("subscription_rates", []))


def validate_customer_rates(doc, method=None, fieldname="custom_subscription_rates"):
    seen = set()
    for row in doc.get(fieldname, []):
        if not row.item_group or row.item_group in seen:
            frappe.throw(_("Select each subscription Item Group only once."))
        group = frappe.db.get_value("Item Group", row.item_group,
            ["is_group", "custom_is_subscription"], as_dict=True)
        if not group or group.is_group or not group.custom_is_subscription:
            frappe.throw(_("Enable Is Subscription on Item Group {0} before setting its rates.").format(row.item_group))
        seen.add(row.item_group)
        if any(not isfinite(flt(row.get(field))) or flt(row.get(field)) < 0 for field in RATE_FIELDS):
            frappe.throw(_("Subscription rates must be finite numbers greater than or equal to zero."))


def log_customer_rates(doc, method=None):
    before = doc.get_doc_before_save()
    previous = {row.item_group: row for row in before.get("custom_subscription_rates", [])} if before else {}
    current = {row.item_group: row for row in doc.get("custom_subscription_rates", [])}
    for group in sorted(previous.keys() | current.keys()):
        old = previous.get(group) or {}
        row = current.get(group) or {}
        if group in previous and group in current and all(
            flt(old.get(field)) == flt(row.get(field)) for field in RATE_FIELDS
        ):
            continue
        frappe.get_doc({
            "doctype": "Billing Subscription Rate", "customer": doc.name, "item_group": group,
            "rate_scope": "Customer", "effective_from": today(),
            **{history: flt(row.get(field)) for field, history in zip(RATE_FIELDS, HISTORY_FIELDS)},
        }).insert(ignore_permissions=True)


def get_group_rate(customer, item_group, field, target_date):
    if not item_group:
        return None
    history_field = HISTORY_FIELDS[RATE_FIELDS.index(field)]
    filters = {"customer": customer.name, "item_group": item_group}
    records = frappe.get_all("Billing Subscription Rate", filters={
        **filters, "effective_from": ["<=", getdate(target_date)],
    }, fields=["effective_to", history_field], order_by="effective_from desc, creation desc, name desc")
    for record in records:
        if not record.effective_to or getdate(record.effective_to) >= getdate(target_date):
            return flt(record.get(history_field))
    has_future_history = frappe.db.exists("Billing Subscription Rate", {
        **filters, "effective_from": [">", getdate(target_date)],
    })
    for row in customer.get("custom_subscription_rates", []):
        if row.item_group == item_group:
            if row.creation and getdate(row.creation) > getdate(target_date):
                return None
            if has_future_history and not row.creation:
                return None
            return flt(row.get(field))
    return None


def seed_customer_rates(customer, groups):
    """Copy legacy rates without changing an existing group row or its history."""
    values = {field: flt(customer.get(legacy)) for field, legacy in zip(RATE_FIELDS, LEGACY_FIELDS)}
    if not any(values.values()):
        return
    existing = {row.item_group for row in customer.get("custom_subscription_rates", [])}
    for group in groups:
        if group not in existing:
            row = customer.append("custom_subscription_rates", {"item_group": group, **values})
            row.db_insert()
