import json

import frappe
from frappe import _


VEHICLE_REFERENCE_FIELDS = {
    "Job": ("vehicle_number", "new_vehicle_number"),
    "Task Job": ("vehicle",),
    "Sales Invoice Item": ("custom_registration_number",),
}
INVOICE_JSON_FIELDS = (
    "custom_fleet_data_json",
    "custom_cb_fleet_data_json",
    "custom_installation_data_json",
)
JSON_VEHICLE_KEYS = frozenset({
    "vehicle", "vehicle_no", "vehicle_number", "custom_vehicle",
    "registration_number", "license_plate",
})


def before_rename(doc, method, old, new, merge=False):
    new = (new or "").replace(" ", "").strip().upper()
    if not new:
        frappe.throw(_("License Plate is required."))
    if merge:
        target = frappe.get_doc("Vehicle", new)
        if doc.get("custom_customer") != target.get("custom_customer"):
            frappe.throw(_("Vehicles belonging to different Customers cannot be merged."))
        if doc.get("custom_vehicle_item"):
            frappe.throw(_("Move or reconcile the source Vehicle items before merging. Rename without merging to keep its items."))
    return {"new": new}


def after_rename(doc, method, old, new, merge=False):
    values = {"license_plate": new}
    if doc.meta.has_field("custom_cleaned_licence_plate_number"):
        values["custom_cleaned_licence_plate_number"] = new
    frappe.db.set_value("Vehicle", new, values, update_modified=False)
    for doctype, fields in VEHICLE_REFERENCE_FIELDS.items():
        meta = frappe.get_meta(doctype)
        for field in fields:
            if meta.has_field(field):
                frappe.db.set_value(doctype, {field: old}, field, new, update_modified=False)
    _rename_invoice_references(old, new)
    frappe.clear_document_cache("Vehicle", new)


def _replace_vehicle_references(value, old, new):
    if isinstance(value, list):
        return [_replace_vehicle_references(row, old, new) for row in value]
    if isinstance(value, dict):
        return {
            key: new if key in JSON_VEHICLE_KEYS and entry == old
            else _replace_vehicle_references(entry, old, new)
            for key, entry in value.items()
        }
    return value


def _rename_invoice_references(old, new):
    meta = frappe.get_meta("Sales Invoice")
    for field in INVOICE_JSON_FIELDS:
        if not meta.has_field(field):
            continue
        invoices = frappe.get_all(
            "Sales Invoice", filters={field: ["like", "%" + old + "%"]}, fields=["name", field]
        )
        for invoice in invoices:
            raw = invoice.get(field)
            try:
                data = json.loads(raw)
            except (TypeError, ValueError):
                frappe.throw(_("Invalid vehicle billing JSON in Sales Invoice {0}, field {1}. Correct it before renaming.").format(invoice.name, field))
            updated = _replace_vehicle_references(data, old, new)
            if updated != data:
                frappe.db.set_value("Sales Invoice", invoice.name, field, json.dumps(updated), update_modified=False)
                frappe.clear_document_cache("Sales Invoice", invoice.name)
