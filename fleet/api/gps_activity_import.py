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
    if legacy and installed_items(row["vehicle"], "GPS Device") == [row["gps_item"]]:
        return legacy


def resolve_activity_sim(vehicle, item, activity_date):
    from fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details import validate_sim_activity

    item_type = frappe.db.get_value("Item", item, "custom_item_type")
    if item_type == "SIM":
        return item
    if item_type != "GPS Device":
        frappe.throw(frappe._("Select a GPS Device or SIM item."))
    validate_sim_activity(vehicle, item, activity_date)
    candidates = frappe.get_all("Vehicle Item", filters={
        "parent": vehicle, "parenttype": "Vehicle",
    }, pluck="item")
    sims = frappe.get_all("Item", filters={
        "name": ["in", candidates], "custom_item_type": "SIM",
    }, pluck="name") if candidates else []
    valid = []
    for sim in sims:
        try:
            validate_sim_activity(vehicle, sim, activity_date)
        except frappe.ValidationError:
            continue
        valid.append(sim)
    if len(valid) != 1:
        frappe.throw(frappe._("GPS activity requires exactly one SIM installed on the activity date; found {0}.").format(len(valid)))
    return valid[0]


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
    return rows
