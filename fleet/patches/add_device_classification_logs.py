import frappe
from frappe.utils import get_first_day


def execute():
    for name in ("vehicle_classification_log", "vehicle_classification_history", "vehicle_activity_details"):
        frappe.reload_doc("fleet", "doctype", name)
    from fleet.custom_py.device_classification_logs import sync_device_logs

    _map_unambiguous_activities()
    logs = frappe.get_all("Vehicle Classification Log", filters={"device_item": ["is", "not set"]},
                          fields=["vehicle", "month"])
    periods = {(log.vehicle, get_first_day(log.month)) for log in logs}
    for row in frappe.get_all("Vehicle Activity Details", filters={"gps_item": ["is", "set"]},
                              fields=["vehicle", "last_activity_date"]):
        if row.vehicle and row.last_activity_date:
            periods.add((row.vehicle, get_first_day(row.last_activity_date)))
    for vehicle, month in periods:
        sync_device_logs(vehicle, month)


def _map_unambiguous_activities():
    from fleet.custom_py.device_classification_logs import is_subscription_device
    from fleet.custom_py.device_sim import get_device_group, resolve_device_sim

    rows = frappe.get_all("Vehicle Activity Details", filters={"gps_item": ["is", "not set"]},
                          fields=["name", "vehicle", "item", "last_activity_date"])
    for row in rows:
        if not row.vehicle or not row.item or not row.last_activity_date:
            continue
        devices = frappe.get_all("Vehicle Item", filters={"parent": row.vehicle, "parenttype": "Vehicle"}, pluck="item")
        matches = set()
        for device in set(devices):
            if not is_subscription_device(device):
                continue
            try:
                signal = resolve_device_sim(row.vehicle, device, row.last_activity_date)
            except frappe.ValidationError:
                continue
            if signal == row.item:
                matches.add(device)
        if len(matches) == 1:
            device = matches.pop()
            frappe.db.set_value("Vehicle Activity Details", row.name,
                                {"gps_item": device, "item_group": get_device_group(device)})
