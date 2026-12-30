import frappe


def execute():
    from fleet.custom_py.device_classification_logs import sync_device_logs

    logs = frappe.get_all("Vehicle Classification Log", filters={"device_item": ["is", "not set"]},
                          fields=["vehicle", "month"])
    for log in logs:
        if log.vehicle and log.month and frappe.db.exists("Vehicle", log.vehicle):
            sync_device_logs(log.vehicle, log.month)
