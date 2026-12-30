"""SIM classifications and separate Local/CB activity dates."""

from datetime import timedelta

import frappe
from frappe.utils import get_first_day, get_last_day, getdate


def get_sim_classifications(items: list) -> dict:
    if not items:
        return {}
    rows = frappe.get_all(
        "Item", filters={"name": ["in", list(set(items))], "custom_item_type": "SIM"},
        fields=["name", "custom_sim_type"],
    )
    classifications = {"LOCAL": "Local", "IOT": "CB", "CB": "CB"}
    return {row.name: classifications.get((row.custom_sim_type or "").upper(), "") for row in rows}


def get_sim_activity_dates(vehicle: str, month, customer: str | None = None, include_future: bool = False,
                           item_group: str | None = None, device_item: str | None = None) -> dict:
    dates = {"Local": None, "CB": None}
    if not vehicle or not month:
        return dates
    month_start = get_first_day(month)
    filters = {"vehicle": vehicle}
    if not include_future:
        filters["last_activity_date"] = ["between", [month_start, get_last_day(month_start)]]
    if customer:
        filters["customer"] = customer
    activities = frappe.get_all(
        "Vehicle Activity Details", filters=filters, fields=["item", "gps_item", "last_activity_date"],
        order_by="last_activity_date desc",
    )
    removals = frappe.get_all(
        "Vehicle Item", filters={"parent": vehicle, "parenttype": "Vehicle", "date_of_removal": ["is", "set"]},
        fields=["item", "date_of_removal"],
    )
    classes = get_sim_classifications([row.item for row in activities + removals if row.item])
    if item_group:
        from fleet.custom_py.device_sim import filter_device_sims

        allowed = set(filter_device_sims(list(classes), item_group))
        classes = {item: kind for item, kind in classes.items() if item in allowed}
    for row in activities:
        if device_item and row.gps_item != device_item:
            continue
        classification = classes.get(row.item)
        if classification and dates[classification] is None:
            dates[classification] = row.last_activity_date
    for row in removals:
        classification = classes.get(row.item)
        removed = getdate(row.date_of_removal)
        if not classification or (not include_future and not month_start <= removed <= get_last_day(month_start)):
            continue
        if dates[classification] is None or removed > getdate(dates[classification]):
            dates[classification] = removed
    return dates


def refresh_activity_log_dates(vehicle: str, month) -> None:
    if not vehicle or not month:
        return
    logs = frappe.get_all(
        "Vehicle Classification Log", filters={"vehicle": vehicle},
        fields=["name", "customer", "month", "item_group", "device_item"],
    )
    for log in logs:
        dates = get_sim_activity_dates(vehicle, log.month, log.customer, include_future=True,
                                      item_group=log.item_group, device_item=log.device_item)
        frappe.db.set_value("Vehicle Classification Log", log.name, {
            "local_last_activity_date": dates["Local"], "cb_last_activity_date": dates["CB"],
        }, update_modified=False)


def get_sim_day_counts(vehicle: str, month, item_group: str | None = None, device_item: str | None = None) -> dict:
    rows = frappe.get_all(
        "Vehicle Item", filters={"parent": vehicle, "parenttype": "Vehicle"},
        fields=["item", "status", "date_of_installation", "date_of_removal", "date"],
    )
    classes = get_sim_classifications([row.item for row in rows if row.item])
    if item_group:
        from fleet.custom_py.device_sim import filter_device_sims

        allowed = set(filter_device_sims(list(classes), item_group))
        classes = {item: kind for item, kind in classes.items() if item in allowed}
    events = []
    for row in rows:
        if not classes.get(row.item):
            continue
        installed = row.date_of_installation or (row.date if row.status == "Installed" else None)
        removed = row.date_of_removal or (row.date if row.status == "Removed" else None)
        if installed:
            events.append((getdate(installed), 0, row.item, True))
        if removed:
            events.append((getdate(removed) + timedelta(days=1), 1, row.item, False))
    if not events:
        return {}
    events.sort()
    counts = {"CB": 0, "LOCAL": 0}
    active = set()
    event_index = 0
    current = get_first_day(month)
    month_end = get_last_day(month)
    while current <= month_end:
        while event_index < len(events) and events[event_index][0] <= current:
            _, _, item, installed = events[event_index]
            if installed:
                active.add(item)
            else:
                active.discard(item)
            event_index += 1
        device_active = not device_item or any(
            row.item == device_item
            and (row.date_of_installation or (row.date if row.status == "Installed" else None))
            and getdate(row.date_of_installation or row.date) <= current
            and (not (row.date_of_removal or (row.date if row.status == "Removed" else None))
                 or current <= getdate(row.date_of_removal or row.date))
            for row in rows
        )
        active_classes = {classes[item] for item in active} if device_active else set()
        if "CB" in active_classes:
            counts["CB"] += 1
        elif "Local" in active_classes:
            counts["LOCAL"] += 1
        current += timedelta(days=1)
    return counts


def sync_sim_classification_changes(doc) -> None:
    """Refresh affected monthly logs after persisted SIM installation or removal changes."""
    before = doc.get_doc_before_save()
    old_rows = {row.name: row for row in before.get("custom_vehicle_item", [])} if before else {}
    rows = doc.get("custom_vehicle_item", [])
    classes = get_sim_classifications([row.item for row in rows + list(old_rows.values()) if row.item])
    dates = set()
    fields = ("item", "status", "date_of_installation", "date_of_removal", "date")
    current_names = {row.name for row in rows}
    for row in rows:
        old = old_rows.get(row.name)
        if old and all(old.get(field) == row.get(field) for field in fields):
            continue
        for changed in (old, row):
            if changed and classes.get(changed.item):
                dates.update(get_first_day(changed.get(field)) for field in fields[2:] if changed.get(field))
    for name, old in old_rows.items():
        if name not in current_names and classes.get(old.item):
            dates.update(get_first_day(old.get(field)) for field in fields[2:] if old.get(field))
    if not dates:
        return
    from fleet.custom_py.classification_scheduler import sync_single_vehicle_classification_log

    dates.update(get_first_day(row.month) for row in frappe.get_all(
        "Vehicle Classification Log", filters={"vehicle": doc.name, "month": [">=", min(dates)]}, fields=["month"],
    ))
    for month in sorted(dates):
        sync_single_vehicle_classification_log(doc.name, month)
    refresh_activity_log_dates(doc.name, min(dates))
