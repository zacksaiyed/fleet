"""Populate missing installation display data from invoice charge rows."""

import frappe


def ensure_installation_details(doc, method=None):
    fill_subscription_dates(doc)
    existing = frappe.parse_json(doc.get("custom_installation_data_json") or "[]")
    if existing or not any(row.get("custom_is_installation") for row in doc.get("items", [])):
        return

    from fleet.custom_py.billing import _build_fleet_json_structures

    # Build on a copy to preserve the editable Local and CB fleet tables.
    snapshot = frappe.get_doc(doc.as_dict())
    start_date = doc.get("custom_billing_start_date") or doc.get("posting_date")
    _build_fleet_json_structures(snapshot, start_date)
    doc.custom_installation_data_json = snapshot.custom_installation_data_json


def fill_subscription_dates(doc):
    for field in ("custom_fleet_data_json", "custom_cb_fleet_data_json"):
        rows = frappe.parse_json(doc.get(field) or "[]")
        changed = False
        for row in rows:
            vehicle = row.get("vehicle_no") or row.get("registration_number")
            if row.get("date_of_installation") or not vehicle or not row.get("device_number"):
                continue
            installed = frappe.db.get_value(
                "Vehicle Item",
                {"parent": vehicle, "parenttype": "Vehicle", "item": row["device_number"],
                 "status": "Installed"},
                ["date_of_installation", "date"], as_dict=True,
            )
            date = installed and (installed.date_of_installation or installed.date)
            if date:
                row["date_of_installation"] = str(date)
                changed = True
        if changed:
            doc.set(field, frappe.as_json(rows))
