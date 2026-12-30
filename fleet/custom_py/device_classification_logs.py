"""Persist subscription-device classification without mixing device activity."""

import frappe
from frappe.utils import get_first_day, get_last_day, getdate


def subscription_groups():
    return frappe.get_all("Item Group", filters={"custom_is_subscription": 1, "is_group": 0}, pluck="name")


def is_subscription_device(item):
    from fleet.custom_py.device_sim import get_device_group

    return get_device_group(item) in subscription_groups()


def sync_vehicle_device_changes(doc):
    before = doc.get_doc_before_save()
    fields = ("item", "status", "date_of_installation", "date_of_removal", "date")
    old = {row.name: row for row in before.get("custom_vehicle_item", [])} if before else {}
    months = set()
    for row in doc.get("custom_vehicle_item", []):
        previous = old.get(row.name)
        if previous and all(row.get(field) == previous.get(field) for field in fields):
            continue
        if not is_subscription_device(row.item):
            continue
        for changed in (previous, row):
            if changed:
                months.update(get_first_day(changed.get(field)) for field in fields[2:] if changed.get(field))
    if months:
        months.update(get_first_day(log.month) for log in frappe.get_all(
            "Vehicle Classification Log", filters={"vehicle": doc.name, "month": [">=", min(months)]},
            fields=["month"]))
    for month in months:
        sync_device_logs(doc.name, month)


def on_sim_update(doc, method=None):
    if doc.get("custom_item_type") != "SIM" or not any(
        doc.has_value_changed(field) for field in ("custom_sim_type", "custom_linked_device")
    ):
        return
    frappe.clear_document_cache("Item", doc.name)
    rows = frappe.get_all("Vehicle Item", filters={"item": doc.name, "parenttype": "Vehicle"},
                          fields=["parent", "date_of_installation", "date"])
    for row in rows:
        months = {get_first_day(log.month) for log in frappe.get_all(
            "Vehicle Classification Log", filters={"vehicle": row.parent}, fields=["month"])}
        installed = row.date_of_installation or row.date
        if installed:
            months.add(get_first_day(installed))
        for month in months:
            sync_device_logs(row.parent, month)


def sync_device_logs(vehicle, month):
    from fleet.custom_py.device_sim import get_device_group
    from fleet.custom_py.sim_activity import get_sim_day_counts

    month = get_first_day(month)
    frappe.db.get_value("Vehicle", vehicle, "name", for_update=True)
    doc = frappe.get_doc("Vehicle", vehicle)
    if not doc.custom_customer:
        return
    groups = set(subscription_groups())
    for row in doc.get("custom_vehicle_item", []):
        group = get_device_group(row.item)
        installed = row.date_of_installation or (row.date if row.status == "Installed" else None)
        removed = row.date_of_removal or (row.date if row.status == "Removed" else None)
        if group not in groups or not installed or getdate(installed) > get_last_day(month):
            continue
        if removed and getdate(removed) < month:
            continue
        counts = get_sim_day_counts(vehicle, month, item_group=group, device_item=row.item)
        values = {"customer": doc.custom_customer, "item_group": group,
                  "classification_type": "CB" if counts.get("CB", 0) > counts.get("LOCAL", 0) else "Local",
                  "local_days": counts.get("LOCAL", 0), "cb_days": counts.get("CB", 0)}
        filters = {"vehicle": vehicle, "month": month, "device_item": row.item}
        name = frappe.db.get_value("Vehicle Classification Log", filters, "name")
        log = frappe.get_doc("Vehicle Classification Log", name) if name else frappe.get_doc({
            "doctype": "Vehicle Classification Log", **filters})
        log.update(values)
        log.save(ignore_permissions=True)
        _sync_history(doc, row.item, group)
    for name in frappe.get_all("Vehicle Classification Log", filters={
        "vehicle": vehicle, "month": month, "device_item": ["is", "not set"],
    }, pluck="name"):
        frappe.delete_doc("Vehicle Classification Log", name, ignore_permissions=True)


def _sync_history(vehicle, device, group):
    from fleet.custom_py.device_classification_history import sync_history

    sync_history(vehicle, device, group)
