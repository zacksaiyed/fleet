import frappe

from fleet.custom_py.sim_activity import get_sim_classifications, refresh_activity_log_dates


def execute():
    activities = frappe.get_all("Vehicle Activity Details", fields=["name", "item", "classification"])
    classes = get_sim_classifications([row.item for row in activities if row.item])
    for row in activities:
        if row.item in classes and row.classification != classes[row.item]:
            frappe.db.set_value("Vehicle Activity Details", row.name, "classification", classes[row.item], update_modified=False)
    logs = frappe.get_all("Vehicle Classification Log", fields=["vehicle", "month"])
    vehicles = {}
    for log in logs:
        vehicles[log.vehicle] = log.month
    for vehicle, month in vehicles.items():
        refresh_activity_log_dates(vehicle, month)
