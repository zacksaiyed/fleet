"""Resolve current device classifications from bulk-loaded SIM installation events."""

from frappe.utils import getdate


def active_iot_groups(sim_rows, item_map, as_of_date):
    events = {}
    as_of_date = getdate(as_of_date)
    for row in sim_rows:
        item = item_map.get(row.item)
        if not item or item.custom_sim_type != "IOT" or not item.custom_linked_device:
            continue
        installed = row.date_of_installation or (row.date if row.status == "Installed" else None)
        removed = row.date_of_removal or (row.date if row.status == "Removed" else None)
        key = (row.parent, row.item)
        for day, priority, active in ((installed, 0, True), (removed, 1, False)):
            if day and getdate(day) <= as_of_date:
                event = (getdate(day), priority, active)
                events[key] = max(events.get(key, event), event)
    groups = {}
    for (vehicle, sim), event in events.items():
        if event[2]:
            groups.setdefault(vehicle, set()).add(item_map[sim].custom_linked_device.casefold())
    return groups
