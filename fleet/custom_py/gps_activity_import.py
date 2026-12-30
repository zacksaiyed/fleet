"""Map GPS spreadsheet rows to the SIM signal used by subscription billing."""

import frappe


def installed_items(vehicle, item_type):
    codes = frappe.get_all("Vehicle Item", filters={
        "parent": vehicle, "parenttype": "Vehicle", "status": "Installed",
    }, pluck="item")
    return frappe.get_all("Item", filters={
        "name": ["in", codes], "custom_item_type": item_type,
    }, pluck="name", order_by="name") if codes else []


def find_saved_activity(row):
    filters = {"vehicle": row.get("vehicle"), "customer": row.get("customer"),
        "item": row.get("item"), "last_activity_date": row.get("last_activity_date"),
        "gps_item": row.get("gps_item") or ["is", "not set"]}
    existing = frappe.db.get_value("Vehicle Activity Details", filters, "name")
    if existing or not row.get("gps_item"):
        return existing
    filters["gps_item"] = ["is", "not set"]
    legacy = frappe.db.get_value("Vehicle Activity Details", filters, "name")
    if legacy:
        from fleet.custom_py.device_classification_logs import is_subscription_device
        from fleet.custom_py.device_sim import resolve_device_sim

        codes = frappe.get_all("Vehicle Item", filters={"parent": row["vehicle"], "parenttype": "Vehicle"}, pluck="item")
        matches = set()
        for device in set(codes):
            if not is_subscription_device(device):
                continue
            try:
                signal = resolve_device_sim(row["vehicle"], device, row["last_activity_date"])
            except frappe.ValidationError:
                continue
            if signal == row["item"]:
                matches.add(device)
        if matches == {row["gps_item"]}:
            return legacy


def resolve_activity_sim(vehicle, item, activity_date):
    from fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details import validate_sim_activity

    item_type = frappe.db.get_value("Item", item, "custom_item_type")
    if item_type == "SIM":
        return item
    from fleet.custom_py.device_classification_logs import is_subscription_device

    if not is_subscription_device(item):
        frappe.throw(frappe._("Select a subscription-enabled device or SIM item."))
    from fleet.custom_py.device_sim import resolve_device_sim

    return resolve_device_sim(vehicle, item, activity_date)


@frappe.whitelist(methods=["GET"])
def get_imported_gps_activities(name: str) -> list[dict]:
    doc = frappe.get_doc("Vehicle Activities", name)
    doc.check_permission("read")
    rows = frappe.get_list("Vehicle Activity Details", filters={"vehicle_activity": name},
        fields=["name", "vehicle", "gps_item", "last_activity_date", "classification"],
        order_by="vehicle asc, item asc", limit_page_length=0)
    gps_by_vehicle = {}
    for row in rows:
        if row.vehicle not in gps_by_vehicle:
            frappe.get_doc("Vehicle", row.vehicle).check_permission("read")
            gps_by_vehicle[row.vehicle] = ", ".join(installed_items(row.vehicle, "GPS Device"))
        row["gps_item"] = row.gps_item or gps_by_vehicle[row.vehicle]
        row["item_type"] = frappe.get_cached_value("Item", row.gps_item, "custom_item_type") if row.gps_item else None
    return rows
