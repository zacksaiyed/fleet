"""Resolve SIM signals separately for each installed device Item Group."""

import frappe
from frappe.utils import getdate, get_last_day


def get_device_group(item):
    return (frappe.get_cached_value("Item", item, "item_group")
            or frappe.get_cached_value("Item", item, "custom_item_type")) if item else None


def get_primary_device_group(vehicle_doc, month):
    groups = {}
    period_end = get_last_day(month)
    period_start = period_end.replace(day=1)
    for row in vehicle_doc.get("custom_vehicle_item", []):
        installed = row.get("date_of_installation") or (row.get("date") if row.status == "Installed" else None)
        removed = row.get("date_of_removal") or (row.get("date") if row.status == "Removed" else None)
        if not row.item or not installed or getdate(installed) > period_end:
            continue
        if removed and getdate(removed) < period_start:
            continue
        group = get_device_group(row.item)
        if group:
            groups[group.casefold()] = group
    return groups.get("gps device") or groups.get("dashcam")


def get_sim_billing_group(item, vehicle_doc, month):
    kind = frappe.get_cached_value("Item", item, "custom_sim_type")
    linked = frappe.get_cached_value("Item", item, "custom_linked_device")
    if kind == "IOT" and linked:
        period_end = get_last_day(month)
        for row in vehicle_doc.get("custom_vehicle_item", []):
            installed = row.date_of_installation or (row.date if row.status == "Installed" else None)
            removed = row.date_of_removal or (row.date if row.status == "Removed" else None)
            if (installed and getdate(installed) <= period_end
                    and (not removed or getdate(removed) >= period_end.replace(day=1))
                    and (get_device_group(row.item) or "").casefold() == linked.casefold()):
                return linked
    return get_primary_device_group(vehicle_doc, month)


def filter_device_sims(items, item_group):
    if not items:
        return []
    rows = frappe.get_all("Item", filters={"name": ["in", list(set(items))], "custom_item_type": "SIM"},
                          fields=["name", "custom_sim_type", "custom_linked_device"])
    return [row.name for row in rows if row.custom_sim_type == "Local" or (
        row.custom_sim_type == "IOT" and (row.custom_linked_device or "").casefold() == (item_group or "").casefold())]


def get_device_classification(vehicle, item_group, month):
    from fleet.custom_py.sim_activity import get_sim_day_counts

    logs = frappe.get_all("Vehicle Classification Log", filters={
        "vehicle": vehicle, "month": getdate(month).replace(day=1), "item_group": item_group,
        "device_item": ["is", "set"],
    }, pluck="classification_type")
    if len(logs) == 1:
        return "CB" if logs[0] == "CB" else "LOCAL"
    codes = frappe.get_all("Vehicle Item", filters={"parent": vehicle, "parenttype": "Vehicle"}, pluck="item")
    devices = {code for code in codes if (get_device_group(code) or "").casefold() == (item_group or "").casefold()}
    counts = {"CB": 0, "LOCAL": 0}
    for device in devices:
        device_counts = get_sim_day_counts(vehicle, month, item_group=item_group, device_item=device)
        for kind in counts:
            counts[kind] += device_counts.get(kind, 0)
    return "CB" if counts and counts["CB"] > counts["LOCAL"] else "LOCAL"


def get_device_classification_on_date(vehicle, item_group, as_of_date):
    rows = frappe.get_all("Vehicle Item", filters={"parent": vehicle, "parenttype": "Vehicle"},
                          fields=["item", "status", "date_of_installation", "date_of_removal", "date"])
    allowed = set(filter_device_sims([row.item for row in rows if row.item], item_group))
    events = {}
    as_of_date = getdate(as_of_date)
    for row in rows:
        if row.item not in allowed:
            continue
        installed = row.date_of_installation or (row.date if row.status == "Installed" else None)
        removed = row.date_of_removal or (row.date if row.status == "Removed" else None)
        for day, priority, active in ((installed, 0, True), (removed, 1, False)):
            if day and getdate(day) <= as_of_date:
                event = (getdate(day), priority, active)
                events[row.item] = max(events.get(row.item, event), event)
    for item, event in events.items():
        if event[2] and frappe.get_cached_value("Item", item, "custom_sim_type") == "IOT":
            return "CB"
    return "LOCAL"


def resolve_device_sim(vehicle, item, activity_date):
    from fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details import validate_sim_activity

    validate_sim_activity(vehicle, item, activity_date)
    codes = frappe.get_all("Vehicle Item", filters={"parent": vehicle, "parenttype": "Vehicle"}, pluck="item")
    candidates = filter_device_sims(codes, get_device_group(item))
    valid = []
    for sim in candidates:
        try:
            validate_sim_activity(vehicle, sim, getdate(activity_date))
        except frappe.ValidationError:
            continue
        valid.append(sim)
    iot = [sim for sim in valid if frappe.get_cached_value("Item", sim, "custom_sim_type") == "IOT"]
    selected = iot or valid
    if len(selected) != 1:
        frappe.throw(frappe._("Device activity requires exactly one SIM installed on the activity date for its Item Group; found {0}.").format(len(selected)))
    return selected[0]
