"""Apply the shared TTZ naming series to existing Customers."""

import re

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.model.rename_doc import rename_doc

from fleet.custom_py.customer_custom import get_customer_series_name


def execute():
    customers = frappe.get_all("Customer", fields=["name", "customer_name", "custom_parent_customer", "custom_is_group"],
                               order_by="creation asc, name asc")
    apply_renames(get_rename_plan(customers))


def get_rename_plan(customers: list) -> list:
    # Continue beyond existing TTZ IDs, including IDs created before this patch.
    highest = max((int(match.group(1)) for row in frappe.get_all("Customer", pluck="name")
                   if (match := re.fullmatch(r"TTZ-(?:.*-)?(\d{5,})", row))), default=0)
    frappe.db.sql("INSERT IGNORE INTO `tabSeries` (name, current) VALUES (%s, 0)", ("TTZ-CUSTOMER-",))
    frappe.db.sql("UPDATE `tabSeries` SET current = GREATEST(current, %s) WHERE name = %s",
                  (highest, "TTZ-CUSTOMER-"))
    plan = []
    for customer in customers:
        match = re.fullmatch(r"TTZ-(?:.*-)?(\d{5,})", customer.name)
        serial = match.group(1) if match else getseries("TTZ-CUSTOMER-", 5)
        target = get_customer_series_name(customer, serial)
        if customer.name == target:
            continue
        if frappe.db.exists("Customer", target):
            frappe.throw(_("Cannot rename Customer {0} to {1}: that Customer ID already exists.").format(
                customer.name, target))
        plan.append((customer.name, target))
    return plan


def apply_renames(plan: list) -> None:
    for old, new in plan:
        customer_name = frappe.db.get_value("Customer", old, "customer_name")
        rename_doc("Customer", old, new, merge=False, ignore_permissions=True,
                   show_alert=False, rebuild_search=False)
        # ERPNext's Customer Name naming mode also changes the display name on rename.
        frappe.db.set_value("Customer", new, "customer_name", customer_name, update_modified=False)
    if plan:
        frappe.clear_cache(doctype="Customer")
