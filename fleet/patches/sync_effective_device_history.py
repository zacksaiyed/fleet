import frappe


def execute():
    from fleet.custom_py.device_classification_logs import sync_device_logs

    periods = {(row.vehicle, row.month) for row in frappe.get_all(
        "Vehicle Classification Log", filters={"device_item": ["is", "set"]}, fields=["vehicle", "month"])}
    for vehicle, month in periods:
        if vehicle and month and frappe.db.exists("Vehicle", vehicle):
            sync_device_logs(vehicle, month)
