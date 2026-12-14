import frappe


@frappe.whitelist(methods=["GET"])
def get_vehicle_jobs(vehicle: str) -> list[dict]:
    doc = frappe.get_doc("Vehicle", vehicle)
    doc.check_permission("read")
    numbers = list({doc.name, doc.license_plate} - {None, ""})
    return frappe.get_list(
        "Job",
        or_filters={"vehicle_number": ["in", numbers], "new_vehicle_number": ["in", numbers]},
        fields=["name", "task_type", "status", "date"],
        order_by="date desc, creation desc, name desc",
        limit_page_length=0,
    )
