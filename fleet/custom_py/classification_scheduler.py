from fleet.api.error_handling import handle_api_errors

import frappe
from frappe.utils import getdate, add_months, add_days, nowdate

def compute_vehicle_monthly_classification(vehicle_name, date):
    """
    Computes classification (CB or LOCAL) for a vehicle for a given month:
    - Counts days of CB vs Local in the month from Vehicle Classification History.
    - If CB > LOCAL -> CB
    - If LOCAL > CB -> LOCAL
    - If CB == LOCAL (Tie): returns classification from Vehicle Master (custom_vehicle_type),
      or fallback to installed SIM item custom_sim_type, or latest classification as of month end.
    """

    t_date = getdate(date)
    month_start = getdate(f"{t_date.year}-{t_date.month:02d}-01")
    month_end = add_days(add_months(month_start, 1), -1)

    from fleet.custom_py.sim_activity import get_sim_day_counts

    sim_counts = get_sim_day_counts(vehicle_name, date)
    if sim_counts and sim_counts["CB"] != sim_counts["LOCAL"]:
        return "CB" if sim_counts["CB"] > sim_counts["LOCAL"] else "LOCAL"

    history = frappe.db.get_all(
        "Vehicle Classification History",
        filters=[
            ["vehicle", "=", vehicle_name],
            ["effective_date", "<=", month_end],
            ["device_item", "is", "not set"]
        ],
        fields=["effective_date", "vehicle_classification", "creation"],
        order_by="effective_date asc, creation asc"
    )

    counts = {"CB": 0, "LOCAL": 0}
    current_d = month_start
    latest_class_as_of_month_end = None

    if history:
        while current_d <= month_end:
            active_c = None
            for h in history:
                if getdate(h.effective_date) <= current_d:
                    c_val = "CB" if (h.vehicle_classification or "").upper() == "CB" else "LOCAL"
                    active_c = c_val

            if active_c:
                counts[active_c] = counts.get(active_c, 0) + 1
                latest_class_as_of_month_end = active_c
            current_d = add_days(current_d, 1)

    # Tie condition or No History: Check Vehicle Master first
    if counts["CB"] == counts["LOCAL"]:
        v_doc = frappe.db.get_value("Vehicle", vehicle_name, ["custom_vehicle_type"], as_dict=True)
        if v_doc and v_doc.get("custom_vehicle_type"):
            v_type = (v_doc.custom_vehicle_type or "").upper()
            return "CB" if v_type == "CB" else "LOCAL"

        # Fallback to SIM item custom_sim_type
        sim_items = frappe.db.sql("""
            SELECT vi.item, i.custom_sim_type
            FROM `tabVehicle Item` vi
            JOIN `tabItem` i ON vi.item = i.name
            WHERE vi.parent = %s AND vi.status = 'Installed' AND vi.date <= %s
        """, (vehicle_name, month_end), as_dict=True)
        if sim_items and sim_items[0].custom_sim_type:
            return "CB" if sim_items[0].custom_sim_type.upper() == "IOT" else "LOCAL"

        return latest_class_as_of_month_end or "LOCAL"
    elif counts["CB"] > counts["LOCAL"]:
        return "CB"
    else:
        return "LOCAL"


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def generate_vehicle_classification_logs(target_date: str | None = None):
    from fleet.custom_py.device_classification_logs import sync_device_logs
    from frappe.utils import get_first_day

    frappe.has_permission("Vehicle Classification Log", "write", throw=True)
    target_date = get_first_day(target_date or nowdate())
    vehicles = frappe.get_all("Vehicle", filters={"custom_customer": ["is", "set"]}, pluck="name")
    for vehicle in vehicles:
        sync_device_logs(vehicle, target_date)
    return {"status": "success", "processed_vehicles": len(vehicles), "month": target_date}


def sync_single_vehicle_classification_log(vehicle_name, target_date=None):
    from fleet.custom_py.device_classification_logs import sync_device_logs
    from frappe.utils import get_first_day

    if not vehicle_name or not frappe.db.exists("Vehicle", vehicle_name):
        return
    month = get_first_day(target_date or nowdate())
    sync_device_logs(vehicle_name, month)
    name = frappe.db.get_value("Vehicle Classification Log", {
        "vehicle": vehicle_name, "month": month, "device_item": ["is", "set"],
    }, "name")
    return frappe.get_doc("Vehicle Classification Log", name) if name else None
