"""Seed missing customer component groups from installed vehicle items."""

import frappe
from frappe.query_builder.functions import Trim

from fleet.custom_py.customer_custom import sync_vehicle_component_prices


def execute():
    vehicle = frappe.qb.DocType("Vehicle")
    installed = frappe.qb.DocType("Vehicle Item")
    item = frappe.qb.DocType("Item")
    price = frappe.qb.DocType("Customer Component Price")
    rows = (
        frappe.qb.from_(vehicle)
        .join(installed).on((installed.parent == vehicle.name) & (installed.parenttype == "Vehicle"))
        .join(item).on(item.name == Trim(installed.item))
        .left_join(price).on((price.parent == vehicle.custom_customer) & (price.item_group == item.item_group))
        .select(vehicle.name, vehicle.custom_customer, item.item_group)
        .where((installed.status == "Installed") & (vehicle.custom_customer != "") & price.name.isnull())
        .orderby(installed.date_of_installation)
    ).run(as_dict=True)
    covered = set()
    for row in rows:
        key = (row.custom_customer, row.item_group)
        if key in covered:
            continue
        sync_vehicle_component_prices(frappe.get_doc("Vehicle", row.name))
        covered.add(key)
