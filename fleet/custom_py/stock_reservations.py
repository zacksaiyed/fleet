"""Whole-item reservations for the Job and technician inventory pickers."""

import frappe
from frappe.query_builder.functions import Cast, Coalesce
from pypika.terms import ExistsCriterion


def _whole_items(query, child, doctype):
    # During upgrades old tables still reserve the entire item.
    if frappe.db.has_column(doctype, "serial_no"):
        query = query.where(Coalesce(child.serial_no, "") == "")
    return query


def active_installations(item, exclude_job=None):
    row = frappe.qb.DocType("Job Item")
    job = frappe.qb.DocType("Job")
    query = (
        frappe.qb.from_(row).join(job).on(job.name == row.parent)
        .select(row.parent)
        .where(row.item == item)
        .where(row.installed_or_removed == "Installed")
        .where(job.status.notin(["Cancelled", "Completed"]))
    )
    if exclude_job:
        query = query.where(job.name != exclude_job)
    return _whole_items(query, row, "Job Item")


def pending_transfers(warehouse, *, item=None, items=None):
    row = frappe.qb.DocType("Material Transfer Item")
    transfer = frappe.qb.DocType("Material Transfer")
    query = (
        frappe.qb.from_(row).join(transfer).on(transfer.name == row.parent)
        .select(row.item)
        .where(transfer.source == warehouse)
        .where(transfer.docstatus < 2)
    )
    if items is not None:
        query = query.where(row.item.isin(items)).where(
            transfer.workflow_state.notin(["Approved", "Rejected", "Cancelled"])
        )
    else:
        query = query.where(row.item == item).where(transfer.workflow_state == "Approval Pending")
    return _whole_items(query, row, "Material Transfer Item")


def available_job_items(warehouse, *, exclude_job=None, check_lock=False):
    stock = frappe.qb.DocType("Bin")
    item = frappe.qb.DocType("Item")
    query = (
        frappe.qb.from_(stock).join(item).on(item.name == stock.item_code)
        .select(
            item.name.as_("item"), item.item_name, item.custom_imei_no, item.custom_sim_type,
            item.custom_sensor_unique_number, item.custom_temperature_serial_number,
            item.custom_dashcam_unique_number,
        )
        .where(stock.warehouse == warehouse)
        .where(stock.actual_qty > 0)
        .where(item.disabled == 0)
        .where(ExistsCriterion(active_installations(item.name, exclude_job)).negate())
        .where(ExistsCriterion(pending_transfers(warehouse, item=item.name)).negate())
        .orderby(item.custom_item_type, item.item_name)
    )
    if check_lock:
        query = query.where(Coalesce(item.custom_is_locked, 0) == 0).select(
            item.custom_item_type.as_("item_type"), item.brand, item.custom_is_locked,
            stock.actual_qty.as_("qty"),
        )
    else:
        query = query.select(
            Coalesce(item.custom_item_type, "").as_("item_type"),
            Coalesce(item.brand, "").as_("brand"),
            Cast(stock.actual_qty, "UNSIGNED").as_("qty"),
        )
    return query.run(as_dict=True)
