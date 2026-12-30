"""Apply site-approved group prices without erasing legacy brand price history."""

import frappe
from frappe import _
from frappe.utils import flt, getdate, now_datetime


REASON = "Approved Item Group price during database restore"


def execute():
    overrides = frappe.conf.get("fleet_item_group_price_overrides") or []
    if not overrides:
        return
    frappe.reload_doc("fleet", "doctype", "customer_component_price_history")
    for override in overrides:
        _apply_override(override)


def _apply_override(override):
    customer, group = override["customer"], override["item_group"]
    rate, currency = flt(override["rate"]), override["currency"]
    if not frappe.db.exists("Customer", customer) or not frappe.db.exists("Item Group", group):
        frappe.throw(_("Approved price override references a missing Customer or Item Group."))
    filters = {"customer": customer, "item_group": group, "change_reason": REASON,
               "rate": rate, "price_currency": currency, "is_legacy_brand_rate": 0}
    if frappe.db.exists("Customer Component Price History", filters):
        return
    brands = set(frappe.get_all("Brand", filters={"custom_item_type": group}, pluck="name"))
    current = [row for row in frappe.get_all("Customer Component Price", filters={"parent": customer},
               fields=["name", "brand", "item_group", "customer_price", "price_currency", "effective_from", "effective_to"])
               if row.item_group == group or (not row.item_group and row.brand in brands)]
    if not current:
        frappe.throw(_("No legacy component prices match the approved Item Group override."))
    start = min((getdate(row.effective_from) for row in current if row.effective_from), default=getdate())
    history = [row for row in frappe.get_all("Customer Component Price History", filters={"customer": customer},
               fields=["name", "brand", "item_group", "rate", "price_currency", "effective_from", "effective_to"])
               if (row.item_group == group or (not row.item_group and row.brand in brands))
               and (not row.effective_to or getdate(row.effective_to) >= start)]
    from fleet.fleet.doctype.billing_audit_log.billing_audit_log import log_billing_event

    log_billing_event("Customer", customer, "Pricing Changed",
                      old_value={"current_prices": current, "price_history": history},
                      new_value={"item_group": group, "rate": rate, "currency": currency},
                      remarks=REASON)
    for row in history:
        frappe.db.set_value("Customer Component Price History", row.name,
                            {"is_legacy_brand_rate": 1, "item_group": group}, update_modified=False)
    for row in current:
        frappe.db.set_value("Customer Component Price", row.name,
                            {"item_group": group, "customer_price": rate,
                             "price_currency": currency, "use_selling_price": 0}, update_modified=False)
    record = frappe.get_doc({"doctype": "Customer Component Price History", "customer": customer,
                             "item_group": group, "rate": rate, "price_currency": currency,
                             "effective_from": start, "changed_by": frappe.session.user,
                             "changed_on": now_datetime(), "change_reason": REASON,
                             "is_legacy_brand_rate": 0, "use_selling_price": 0})
    record.insert(ignore_permissions=True)
