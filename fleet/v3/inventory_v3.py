"""Inventory lookups for the Technician app."""

import frappe

from fleet.custom_py.accessory_units import warehouse_serials
from fleet.v2.inventory_v2 import _get_auth, _get_tech_warehouse


@frappe.whitelist(methods=["GET"])
def get_job(job: str) -> dict:
    """Return the assigned job with V3 SIM groups and SIM metadata."""
    from fleet.v3.job_details import enrich_job_items
    from fleet.v3.job_response import get_job_response

    if not job:
        return _job_error(400, "MISSING_PARAMS", "job is required.")
    employee, error = _get_auth()
    if error:
        return error
    details = get_job_response(job, employee)
    if details is None:
        return _job_error(404, "NOT_FOUND", "Job not found or you are not assigned to it.")
    enrich_job_items(details)
    return {"status": "success", "job": details}


@frappe.whitelist(methods=["GET"])
def get_vehicle_details(vehicle_number: str, task: str, task_type: str) -> dict:
    """Use the same task assignment, customer and vehicle checks as V2."""
    from fleet.v2.task_v2 import get_vehicle_details as vehicle_details
    from fleet.v3.job_details import vehicle_asset_groups

    result = vehicle_details(vehicle_number, task, task_type)
    if result.get("status") == "success":
        result["installed_items"] = vehicle_asset_groups(result.get("installed_items", []))
    return result


def _job_error(status: int, code: str, message: str) -> dict:
    frappe.local.response["http_status_code"] = status
    return {"status": "error", "code": code, "message": message}


@frappe.whitelist(methods=["GET"])
def get_installation_items() -> list[str] | dict:
    """Return readable Item Group names that enable installation."""
    employee, error = _get_auth()
    if error:
        return error
    return frappe.get_list(
        "Item Group",
        filters={"custom_is_installation": 1},
        pluck="name",
        order_by="name asc",
        limit_page_length=0,
    )


@frappe.whitelist(methods=["GET"])
def get_linked_device_groups() -> list[dict] | dict:
    """Return eligible groups with readable linked IOT SIMs and unrestricted Local SIMs."""
    employee, error = _get_auth()
    if error:
        return error
    groups = frappe.get_list(
        "Item Group",
        filters={"custom_is_installation": 1, "custom_is_subscription": 1},
        pluck="name",
        order_by="name asc",
        limit_page_length=0,
    )
    if not groups:
        return []

    sims = frappe.get_list(
        "Item",
        filters={"custom_item_type": "SIM", "custom_sim_type": ["in", ["IOT", "Local"]]},
        or_filters=[["custom_sim_type", "=", "Local"], ["custom_linked_device", "in", groups]],
        fields=["name", "custom_linked_device", "custom_sim_type"],
        order_by="name asc",
        limit_page_length=0,
    )
    sims_by_group = {group: [] for group in groups}
    for sim in sims:
        if sim.custom_sim_type == "Local":
            for group in groups:
                sims_by_group[group].append(sim.name)
        else:
            sims_by_group[sim.custom_linked_device].append(sim.name)

    return [{"item_group": group, "sim_items": sims_by_group[group]} for group in groups]


@frappe.whitelist(methods=["GET"])
def get_my_warehouse_inventory() -> dict:
    """Return installation-enabled stock with SIM Local and nested SIM IOT groups."""
    employee, error = _get_auth()
    if error:
        return error
    return _warehouse_inventory(employee)


@frappe.whitelist(methods=["GET"])
def get_select_items() -> dict:
    """Return the logged-in technician's V3 warehouse inventory."""
    employee, error = _get_auth()
    if error:
        return error
    return _warehouse_inventory(employee)


@frappe.whitelist(methods=["GET"])
def get_inventory() -> dict:
    """Keep existing inventory clients compatible with get_select_items."""
    return get_select_items()


@frappe.whitelist(methods=["GET"])
def card_view() -> dict:
    """Return installation-enabled Item Group cards and separate Local/IOT SIM totals."""
    employee, error = _get_auth()
    if error:
        return error
    warehouse = _get_tech_warehouse(employee)
    groups = frappe.get_list(
        "Item Group", filters={"custom_is_installation": 1},
        pluck="name", order_by="name asc", limit_page_length=0,
    )
    rows = frappe.db.sql(
        """SELECT item.item_group, item.custom_sim_type, SUM(bin.actual_qty) AS qty
           FROM `tabBin` bin
           JOIN `tabItem` item ON item.name = bin.item_code
           WHERE bin.warehouse = %s AND bin.actual_qty > 0
             AND item.disabled = 0 AND item.custom_is_locked = 0
           GROUP BY item.item_group, item.custom_sim_type""",
        (warehouse,), as_dict=True,
    ) if warehouse else []
    totals = {}
    sim_totals = {"Local": 0, "IOT": 0}
    for row in rows:
        totals[row.item_group] = totals.get(row.item_group, 0) + row.qty
        if row.item_group == "SIM" and row.custom_sim_type in sim_totals:
            sim_totals[row.custom_sim_type] += row.qty

    cards = []
    for group in groups:
        if group == "SIM":
            cards.extend({"item_group": f"SIM {sim_type}", "qty": qty} for sim_type, qty in sim_totals.items())
        else:
            cards.append({"item_group": group, "qty": totals.get(group, 0)})
    return {"status": "success", "warehouse": warehouse, "cards": cards}


def _warehouse_inventory(employee: str) -> dict:
    warehouse = _get_tech_warehouse(employee)
    if not warehouse:
        return {"status": "success", "warehouse": None, "summary": [], "groups": []}

    installation_groups = frappe.get_list(
        "Item Group", filters={"custom_is_installation": 1},
        pluck="name", order_by="name asc", limit_page_length=0,
    )
    if not installation_groups:
        return {"status": "success", "warehouse": warehouse, "summary": [], "groups": []}
    icons = dict(frappe.get_all(
        "Item Type", filters={"name": ["in", installation_groups]}, fields=["name", "icon"], as_list=True,
    ))

    rows = frappe.db.sql(
        """SELECT item.item_group AS item_type, item.custom_item_type,
                  item_type.icon, item.name AS item_code, item.item_name, item.brand,
                  item.custom_sim_type, item.custom_linked_device, bin.actual_qty AS qty
           FROM `tabBin` bin
           JOIN `tabItem` item ON item.name = bin.item_code
           LEFT JOIN `tabItem Type` item_type ON item_type.name = item.item_group
           WHERE bin.warehouse = %s AND bin.actual_qty > 0
             AND item.disabled = 0 AND item.custom_is_locked = 0
             AND item.item_group IN %s
           ORDER BY item.item_group, item.item_name, item.name""",
        (warehouse, installation_groups), as_dict=True,
    )
    # Serial policy follows Item Type even when both accessories share one Item Group.
    serials = warehouse_serials(warehouse, [
        {"item_code": row.item_code, "item_type": row.custom_item_type or row.item_type}
        for row in rows
    ])
    groups = {}
    sim_groups = set()
    iot_groups = set()
    for row in rows:
        label = _inventory_group_name(row)
        if label not in groups:
            groups[label] = {"item_type": label, "icon": row.icon, "total_qty": 0, "items": []}
        item = {key: row[key] for key in ("item_code", "item_name", "brand", "qty")}
        if row.item_code in serials:
            item["serial_nos"] = serials[row.item_code]
        if row.item_type == "SIM":
            sim_groups.add(label)
            if row.custom_sim_type == "IOT":
                iot_groups.add(label)
            item["custom_sim_type"] = row.custom_sim_type
            item["custom_linked_device"] = row.custom_linked_device if row.custom_sim_type == "IOT" else None
        groups[label]["total_qty"] += row.qty
        groups[label]["items"].append(item)

    if iot_groups:
        subgroups = [groups.pop(label) for label in sorted(iot_groups)]
        groups["SIM IOT"] = {
            "item_type": "SIM IOT", "icon": subgroups[0]["icon"],
            "total_qty": sum(group["total_qty"] for group in subgroups), "groups": subgroups,
        }
        sim_groups.difference_update(iot_groups)
        sim_groups.add("SIM IOT")

    summary = []
    for item_group in installation_groups:
        labels = sorted(sim_groups | {"SIM Local", "SIM IOT"}) if item_group == "SIM" else [item_group]
        for label in labels:
            summary.append({"item_type": label, "icon": icons.get(item_group) or "", "qty": groups.get(label, {}).get("total_qty", 0)})
    return {"status": "success", "warehouse": warehouse, "summary": summary, "groups": list(groups.values())}


def _inventory_group_name(row) -> str:
    if row.item_type != "SIM":
        return row.item_type
    if row.custom_sim_type == "Local":
        return "SIM Local"
    if row.custom_sim_type == "IOT":
        return f"SIM IOT {row.custom_linked_device}" if row.custom_linked_device else "SIM IOT (Unlinked)"
    return "SIM (Unspecified)"
