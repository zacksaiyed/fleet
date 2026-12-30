"""Record the effective SIM signal, preferring linked IOT over Local fallback."""

from datetime import timedelta

import frappe
from frappe.utils import getdate


def sync_history(vehicle, device, group):
    events = _effective_events(vehicle, device, group)
    scope = {"vehicle": vehicle.name, "device_item": device}
    keep = set()
    for day, event, kind, signal in events:
        filters = {**scope, "effective_date": day, "event_type": event,
                   "vehicle_classification": kind, "item": signal or ["is", "not set"]}
        name = frappe.db.get_value("Vehicle Classification History", filters, "name")
        if not name:
            doc = frappe.get_doc({"doctype": "Vehicle Classification History", **scope,
                                  "effective_date": day, "event_type": event, "item": signal,
                                  "vehicle_classification": kind, "customer": vehicle.custom_customer,
                                  "item_group": group})
            doc.insert(ignore_permissions=True)
            name = doc.name
        keep.add(name)
    for name in frappe.get_all("Vehicle Classification History", filters=scope, pluck="name"):
        if name not in keep:
            frappe.delete_doc("Vehicle Classification History", name, ignore_permissions=True)


def _effective_events(vehicle, device, group):
    from fleet.custom_py.device_sim import filter_device_sims

    rows = vehicle.get("custom_vehicle_item", [])
    allowed = set(filter_device_sims([row.item for row in rows if row.item], group))
    devices, signals, boundaries = [], [], set()
    for row in rows:
        if row.item != device and row.item not in allowed:
            continue
        installed = row.date_of_installation or (row.date if row.status == "Installed" else None)
        removed = row.date_of_removal or (row.date if row.status == "Removed" else None)
        if not installed:
            continue
        start = getdate(installed)
        end = getdate(removed) + timedelta(days=1) if removed else None
        boundaries.add(start)
        if end:
            boundaries.add(end)
        if row.item == device:
            devices.append((start, end))
        else:
            kind = "CB" if frappe.get_cached_value("Item", row.item, "custom_sim_type") == "IOT" else "Local"
            signals.append((row.item, start, end, kind))

    previous = None
    events = []
    for day in sorted(boundaries):
        current = None
        if any(start <= day and (not end or day < end) for start, end in devices):
            active = [row for row in signals if row[1] <= day and (not row[2] or day < row[2])]
            iot = [row for row in active if row[3] == "CB"]
            selected = iot or active
            if selected:
                codes = {row[0] for row in selected}
                current = ("CB" if iot else "Local", next(iter(codes)) if len(codes) == 1 else None)
        if current == previous:
            continue
        if previous:
            events.append((day - timedelta(days=1), "Removed", *previous))
        if current:
            events.append((day, "Installed", *current))
        previous = current
    return events
