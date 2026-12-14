from fleet.custom_py.warehouse_company import global_stock_company
import frappe
from frappe import _
from fleet.custom_py.item_warehouse import update_item_warehouse

@frappe.whitelist()
def get_group_by_count(doctype, current_filters, field):
    """Include every Vehicle customer in the sidebar, retaining read permissions."""
    if doctype != "Vehicle" or field != "custom_customer":
        from frappe.desk.listview import get_group_by_count as standard_get_group_by_count

        return standard_get_group_by_count(doctype, current_filters, field)

    return frappe.get_list(
        "Vehicle",
        filters=frappe.parse_json(current_filters) or [],
        group_by="`tabVehicle`.custom_customer",
        fields=["count(*) as count", "`custom_customer` as name"],
        order_by="count desc, custom_customer asc",
        limit_page_length=0,
    )

def validate_vehicle(doc, method=None):
    if doc.license_plate:
        normalized = doc.license_plate.replace(" ", "").upper()
        doc.license_plate = normalized
        doc.custom_cleaned_licence_plate_number = normalized
        if doc.is_new():
            doc.name = normalized
            
            for df in doc.meta.get_table_fields():
                for row in doc.get(df.fieldname) or []:
                    row.parent = normalized

    # Clean and strip any accidental whitespace from item codes
    for row in doc.get("custom_vehicle_item") or []:
        if row.item:
            row.item = row.item.strip()
        _sync_vehicle_item_dates(row)

    # --- YAHAN SE NAYA CODE ADD KAREIN ---
    if doc.get("custom_vehicle_item"):
        for row in doc.custom_vehicle_item:
            if row.item:
                item_data = frappe.db.get_value("Item", row.item, ["custom_mac_id", "custom_mobile_number", "custom_item_type"], as_dict=True)
                if item_data:
                    type_val = str(item_data.get("custom_item_type") or row.get("item_type") or "").strip().upper()
                    if type_val == "SIM":
                        row.custom_device_id = item_data.get("custom_mobile_number")
                    else:
                        row.custom_device_id = item_data.get("custom_mac_id")
    # --- YAHAN TAK ---

    _remove_duplicate_vehicle_items(doc)
    _check_installed_items_exist(doc)
    _check_item_not_installed_elsewhere(doc)
    update_vechile_status(doc)

    # Re-index all child table rows to ensure consecutive numbering (idx)
    for i, row in enumerate(doc.get("custom_vehicle_item") or []):
        row.idx = i + 1


def _sync_vehicle_item_dates(row):
    if row.status == "Installed":
        if row.has_value_changed("date"):
            row.date_of_installation = row.date
        elif row.has_value_changed("date_of_installation"):
            row.date = row.date_of_installation
        elif row.date and row.date != row.date_of_installation:
            row.date_of_installation = row.date
        elif row.date_of_installation and not row.date:
            row.date = row.date_of_installation
        elif not row.date and not row.date_of_installation:
            today = frappe.utils.nowdate()
            row.date = today
            row.date_of_installation = today
    elif row.status == "Removed":
        row.date_of_removal = row.date_of_removal or row.date or frappe.utils.nowdate()


def update_vechile_status(doc):
    if not doc.custom_vehicle_item:
        return
    for row in doc.custom_vehicle_item:
        if row.has_value_changed("status"):
            if row.status == "Installed":
                if not row.date_of_installation and not row.date:
                    row.date_of_installation = frappe.utils.nowdate()
                    row.date = frappe.utils.nowdate()
            elif row.status == "Removed":
                if not row.date_of_removal:
                    row.date_of_removal = frappe.utils.nowdate()

def _check_installed_items_exist(doc):
    """Block save if an Installed item doesn't exist in the Item master."""
    for row in doc.get("custom_vehicle_item") or []:
        if row.status == "Installed" and row.item and not frappe.db.exists("Item", row.item):
            frappe.throw(
                f"Item <b>{row.item}</b> does not exist in the Item master. "
                f"Create it first before importing vehicle <b>{doc.name}</b>."
            )


def _check_item_not_installed_elsewhere(doc):
    """Block save if an Installed item is already Installed in another vehicle."""
    for row in doc.get("custom_vehicle_item") or []:
        if row.status != "Installed" or not row.item:
            continue

        other_vehicle = frappe.db.get_value(
            "Vehicle Item",
            {"item": row.item, "status": "Installed", "parent": ["!=", doc.name]},
            "parent",
        )
        if other_vehicle:
            frappe.throw(
                f"Item <b>{row.item}</b> is already marked as Installed in vehicle "
                f"<b>{other_vehicle}</b>. Mark it as Removed there before installing "
                f"it in <b>{doc.name}</b>."
            )


def _remove_duplicate_vehicle_items(doc):
    """Drop custom_vehicle_item rows that repeat the same item + status."""
    rows = doc.get("custom_vehicle_item") or []
    seen = set()
    unique_rows = []
    for row in rows:
        key = (row.item, row.status)
        if row.item and key in seen:
            continue
        if row.item:
            seen.add(key)
        unique_rows.append(row)

    if len(unique_rows) != len(rows):
        for idx, row in enumerate(unique_rows, 1):
            row.idx = idx
        doc.set("custom_vehicle_item", unique_rows)


def after_insert_vehicle(doc, _method=None):
    if not doc.custom_customer:
        return

    customer_warehouse = frappe.db.get_value(
        "Warehouse",
        {"custom_customer_name": doc.custom_customer, "disabled": 0, "company": global_stock_company()},
        "name",
    )
    if not customer_warehouse:
        return

    if _is_data_import(doc):
        _move_imported_installed_items_to_customer_warehouse(doc, customer_warehouse)
        return

    # Query DB directly — child rows are committed before after_insert fires
    rows = frappe.get_all(
        "Vehicle Item",
        filters={"parent": doc.name, "status": "Installed"},
        fields=["item"],
    )
    for row in rows:
        if row.item:
            update_item_warehouse(row.item, customer_warehouse)

    create_vehicle_classification_history(doc.name, doc.custom_customer, doc.get("custom_vehicle_item") or [])
    sync_gps_installation_status_logs(doc)


def create_vehicle_classification_history(vehicle, customer, rows, effective_date=None):
    if not vehicle or not customer or not rows:
        return

    for row in rows:
        status = getattr(row, "installed_or_removed", None) or getattr(row, "status", None)
        if status != "Installed":
            continue
        if (getattr(row, "item_type", "") or "").lower() != "sim":
            continue
        item = getattr(row, "item", None)
        if not item:
            continue

        sim_type = frappe.db.get_value("Item", item, "custom_sim_type")
        if not sim_type:
            continue

        classification = "CB" if sim_type.upper() == "IOT" else sim_type

        row_effective_date = effective_date or getattr(row, "date_of_installation", None) or getattr(row, "date", None) or frappe.utils.nowdate()
        filters = {
            "vehicle": vehicle,
            "customer": customer,
            "effective_date": row_effective_date,
            "vehicle_classification": classification,
            "item": item,
        }
        if frappe.db.exists("Vehicle Classification History", filters):
            continue

        frappe.get_doc({
            "doctype": "Vehicle Classification History",
            **filters,
        }).insert(ignore_permissions=True)

        try:
            from fleet.api.classification_scheduler import sync_single_vehicle_classification_log
            sync_single_vehicle_classification_log(vehicle, row_effective_date)
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"Failed to sync classification log for {vehicle}")


def _is_installed_sim_row(row):
    status = getattr(row, "installed_or_removed", None) or getattr(row, "status", None)
    item_type = (getattr(row, "item_type", "") or "").lower()
    return status == "Installed" and item_type == "sim" and bool(row.item)


def _get_classification_history_rows(doc):
    before = doc.get_doc_before_save()
    current_rows = [
        row for row in doc.get("custom_vehicle_item") or []
        if _is_installed_sim_row(row)
    ]

    if not before:
        return current_rows

    if before.get("custom_customer") != doc.custom_customer:
        return current_rows

    before_rows = {
        (row.item, getattr(row, "installed_or_removed", None) or getattr(row, "status", None), (getattr(row, "item_type", "") or "").lower())
        for row in before.get("custom_vehicle_item") or []
        if row.item
    }

    new_rows = []
    for row in current_rows:
        status = getattr(row, "installed_or_removed", None) or getattr(row, "status", None)
        item_type = (getattr(row, "item_type", "") or "").lower()
        current_key = (row.item, status, item_type)
        if current_key not in before_rows:
            new_rows.append(row)

    return new_rows


def _get_gps_rows_to_log(doc):
    before = doc.get_doc_before_save()
    gps_rows = []
    for row in doc.get("custom_vehicle_item") or []:
        if (getattr(row, "item_type", "") or "").lower() != "gps device":
            continue
        if not row.item:
            continue

        if not before:
            gps_rows.append(row)
            continue

        if before.get("custom_customer") != doc.custom_customer:
            gps_rows.append(row)
            continue

        before_row = None
        for b_row in before.get("custom_vehicle_item") or []:
            if b_row.item == row.item:
                before_row = b_row
                break

        if not before_row or before_row.status != row.status or before_row.date != row.date:
            gps_rows.append(row)

    return gps_rows


def sync_gps_installation_status_logs(doc):
    if not doc.custom_customer:
        return

    rows_to_log = _get_gps_rows_to_log(doc)
    job_name = getattr(doc.flags, "from_job", None)

    for row in rows_to_log:
        event_type = row.status or "Installed"
        event_date = row.date or frappe.utils.nowdate()
        _create_gps_log(doc.name, doc.custom_customer, row.item, event_type, event_date, job_name)

    # Detect deleted GPS rows
    before = doc.get_doc_before_save()
    if before:
        current_items = {r.item for r in doc.get("custom_vehicle_item") or [] if r.item}
        for b_row in before.get("custom_vehicle_item") or []:
            if (getattr(b_row, "item_type", "") or "").lower() == "gps device" and b_row.item:
                if b_row.item not in current_items:
                    _create_gps_log(
                        doc.name,
                        doc.custom_customer,
                        b_row.item,
                        "Removed",
                        frappe.utils.nowdate(),
                        job_name
                    )


def _create_gps_log(vehicle, customer, item, event_type, event_date, job_name=None):
    filters = {
        "vehicle": vehicle,
        "customer": customer,
        "item": item,
        "event_type": event_type,
        "event_date": event_date,
    }
    if job_name:
        filters["job"] = job_name

    if frappe.db.exists("GPS Installation Status Log", filters):
        return

    frappe.get_doc({
        "doctype": "GPS Installation Status Log",
        **filters,
    }).insert(ignore_permissions=True)


def sync_customer_last_billed_upto_date(doc):
    if not doc.custom_customer:
        return
    c_last_billed = frappe.db.get_value("Customer", doc.custom_customer, "custom_last_billed_upto_date")
    if not c_last_billed:
        earliest_date = None
        for row in doc.get("custom_vehicle_item") or []:
            if row.date:
                r_date = frappe.utils.getdate(row.date)
                if not earliest_date or r_date < earliest_date:
                    earliest_date = r_date
        if not earliest_date and getattr(doc, "creation", None):
            earliest_date = frappe.utils.getdate(doc.creation)
        
        if earliest_date:
            init_date = frappe.utils.add_days(earliest_date, -1)
            frappe.db.set_value("Customer", doc.custom_customer, "custom_last_billed_upto_date", init_date)


def on_update_vehicle(doc, _method=None):
    if not doc.custom_customer:
        return

    from fleet.api.sim_activity import sync_sim_classification_changes

    new_rows = _get_classification_history_rows(doc)
    if new_rows:
        create_vehicle_classification_history(doc.name, doc.custom_customer, new_rows)

    sync_sim_classification_changes(doc)
    sync_gps_installation_status_logs(doc)

    if _is_data_import(doc):
        customer_warehouse = frappe.db.get_value(
            "Warehouse",
            {"custom_customer_name": doc.custom_customer, "disabled": 0, "company": global_stock_company()},
            "name",
        )
        if customer_warehouse:
            _move_imported_installed_items_to_customer_warehouse(
                doc,
                customer_warehouse,
                only_newly_installed=True,
            )


def _is_data_import(doc=None):
    if bool(getattr(frappe.flags, "in_import", False) or frappe.flags.get("in_import")):
        return True

    updater_reference = getattr(getattr(doc, "flags", None), "updater_reference", None) if doc else None
    if updater_reference and updater_reference.get("doctype") == "Data Import":
        return True

    return False


def _move_imported_installed_items_to_customer_warehouse(
    doc,
    customer_warehouse,
    only_newly_installed=False,
):
    items = _get_installed_items_to_transfer(doc, only_newly_installed=only_newly_installed)
    if not items:
        return

    store_warehouse = _get_store_warehouse()
    if not store_warehouse:
        frappe.throw(_("Default Warehouse is not set in Stock Settings. Cannot move imported vehicle items."))

    items_to_move = []
    for item_code in items:
        if _item_already_in_customer_warehouse(item_code, customer_warehouse):
            update_item_warehouse(item_code, customer_warehouse)
            continue
        items_to_move.append(item_code)

    if not items_to_move:
        return

    _validate_items_available_in_store(items_to_move, store_warehouse)
    _create_vehicle_import_stock_entry(items_to_move, store_warehouse, customer_warehouse, doc.name)

    for item_code in items_to_move:
        update_item_warehouse(item_code, customer_warehouse)


def _get_installed_items_to_transfer(doc, only_newly_installed=False):
    current_installed = {
        row.item
        for row in doc.get("custom_vehicle_item") or []
        if row.status == "Installed" and row.item
    }
    if not current_installed and doc.name:
        current_installed = {
            row.item
            for row in frappe.get_all(
                "Vehicle Item",
                filters={"parent": doc.name, "status": "Installed"},
                fields=["item"],
            )
            if row.item
        }

    if not current_installed or not only_newly_installed:
        return sorted(current_installed)

    before = doc.get_doc_before_save()
    before_installed = {
        row.item
        for row in (before.get("custom_vehicle_item") if before else []) or []
        if row.status == "Installed" and row.item
    }
    return sorted(current_installed - before_installed)


def _get_store_warehouse():
    from fleet.fleet.doctype.material_transfer.material_transfer import _get_material_transfer_warehouse_config

    return _get_material_transfer_warehouse_config()["store_warehouse"]



def _item_already_in_customer_warehouse(item_code, customer_warehouse):

    qty = frappe.db.get_value(
        "Bin",
        {"item_code": item_code, "warehouse": customer_warehouse},
        "actual_qty",
    ) or 0
    return qty > 0


def _validate_items_available_in_store(items, store_warehouse):
    missing = []
    for item_code in items:
        qty = frappe.db.get_value(
            "Bin",
            {"item_code": item_code, "warehouse": store_warehouse},
            "actual_qty",
        ) or 0
        if qty <= 0:
            missing.append(item_code)

    if missing:
        frappe.throw(
            _(
                "Cannot import vehicle item installation. The following item(s) "
                "are not available in Store warehouse {0}:<br>{1}"
            ).format(store_warehouse, "<br>".join(missing))
        )


def _create_vehicle_import_stock_entry(items, store_warehouse, customer_warehouse, vehicle):
    company = frappe.db.get_value("Warehouse", store_warehouse, "company")
    if not company:
        frappe.throw(_("Company is not set on Store warehouse {0}.").format(store_warehouse))

    stock_entry = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Transfer",
        "purpose": "Material Transfer",
        "company": company,
        "from_warehouse": store_warehouse,
        "to_warehouse": customer_warehouse,
        "remarks": _("Auto-created from Vehicle data import for {0}").format(vehicle),
        "items": [
            {
                "item_code": item_code,
                "qty": 1,
                "s_warehouse": store_warehouse,
                "t_warehouse": customer_warehouse,
                "uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
                "stock_uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
                "conversion_factor": 1,
            }
            for item_code in items
        ],
    })
    stock_entry.insert(ignore_permissions=True)
    stock_entry.submit()


def on_update_vehicle(doc, _method=None):
    frappe.log_error(
        message=f"on_update_vehicle called for {doc.name}. is_import: {_is_data_import(doc)}, customer: {doc.custom_customer}",
        title="Vehicle Import Debug - Start"
    )
    if not _is_data_import(doc) or not doc.custom_customer:
        return

    customer_warehouse = frappe.db.get_value(
        "Warehouse",
        {"custom_customer_name": doc.custom_customer, "disabled": 0, "company": global_stock_company()},
        "name",
    )
    frappe.log_error(
        message=f"customer_warehouse: {customer_warehouse}",
        title="Vehicle Import Debug - Wh"
    )
    if not customer_warehouse:
        return

    _move_imported_installed_items_to_customer_warehouse(
        doc,
        customer_warehouse,
        only_newly_installed=True,
    )

    _move_imported_removed_items_to_store_warehouse(
        doc,
        customer_warehouse,
    )



def _move_imported_removed_items_to_store_warehouse(doc, customer_warehouse):
    installed_items, removed_items = get_installed_and_removed_items(doc)
    frappe.log_error(
        message=f"_move_imported_removed_items_to_store_warehouse: removed_items={removed_items}",
        title="Vehicle Import Debug - Removed Start"
    )
    if not removed_items:
        return

    store_warehouse = _get_store_warehouse()
    if not store_warehouse:
        frappe.throw(_("Default Warehouse is not set in Stock Settings. Cannot move removed vehicle items."))

    transfers = {}
    for item in removed_items:
        current_wh = frappe.db.get_value("Item", item, "custom_current_warehouse") or customer_warehouse
        # Check physical stock
        actual_qty = frappe.db.get_value("Bin", {"item_code": item, "warehouse": current_wh}, "actual_qty") or 0
        frappe.log_error(
            message=f"item: {item}, current_wh: {current_wh}, store_wh: {store_warehouse}, actual_qty: {actual_qty}",
            title="Vehicle Import Debug - Item Stock"
        )
        if current_wh == store_warehouse:
            continue

        if actual_qty <= 0:
            # Just update the field directly, skip stock entry
            update_item_warehouse(item, store_warehouse)
            continue

        key = (current_wh, store_warehouse)
        if key not in transfers:
            transfers[key] = []
        transfers[key].append(item)

    frappe.log_error(
        message=f"transfers to execute: {transfers}",
        title="Vehicle Import Debug - Transfers"
    )

    for (from_wh, to_wh), items in transfers.items():
        if not items:
            continue
        _create_manual_stock_entry(items, from_wh, to_wh, doc.name)
        for item in items:
            update_item_warehouse(item, to_wh)


def _is_data_import(doc=None):
    if bool(getattr(frappe.flags, "in_import", False) or frappe.flags.get("in_import")):
        return True

    updater_reference = getattr(getattr(doc, "flags", None), "updater_reference", None) if doc else None
    if updater_reference and updater_reference.get("doctype") == "Data Import":
        return True

    return False


def _move_imported_installed_items_to_customer_warehouse(
    doc,
    customer_warehouse,
    only_newly_installed=False,
):
    items = _get_installed_items_to_transfer(doc, only_newly_installed=only_newly_installed)
    if not items:
        return

    store_warehouse = _get_store_warehouse()
    if not store_warehouse:
        frappe.throw(_("Default Warehouse is not set in Stock Settings. Cannot move imported vehicle items."))

    items_to_move = []
    for item_code in items:
        if _item_already_in_customer_warehouse(item_code, customer_warehouse):
            update_item_warehouse(item_code, customer_warehouse)
            continue
        items_to_move.append(item_code)

    if not items_to_move:
        return

    _validate_items_available_in_store(items_to_move, store_warehouse)
    _create_vehicle_import_stock_entry(items_to_move, store_warehouse, customer_warehouse, doc.name)

    for item_code in items_to_move:
        update_item_warehouse(item_code, customer_warehouse)


def _get_installed_items_to_transfer(doc, only_newly_installed=False):
    current_installed = {
        row.item
        for row in doc.get("custom_vehicle_item") or []
        if row.status == "Installed" and row.item
    }
    if not current_installed and doc.name:
        current_installed = {
            row.item
            for row in frappe.get_all(
                "Vehicle Item",
                filters={"parent": doc.name, "status": "Installed"},
                fields=["item"],
            )
            if row.item
        }

    if not current_installed or not only_newly_installed:
        return sorted(current_installed)

    before = doc.get_doc_before_save()
    before_installed = {
        row.item
        for row in (before.get("custom_vehicle_item") if before else []) or []
        if row.status == "Installed" and row.item
    }
    return sorted(current_installed - before_installed)


def _get_store_warehouse():
    from fleet.fleet.doctype.material_transfer.material_transfer import _get_material_transfer_warehouse_config

    return _get_material_transfer_warehouse_config()["store_warehouse"]



def _item_already_in_customer_warehouse(item_code, customer_warehouse):

    qty = frappe.db.get_value(
        "Bin",
        {"item_code": item_code, "warehouse": customer_warehouse},
        "actual_qty",
    ) or 0
    return qty > 0


def _validate_items_available_in_store(items, store_warehouse):
    missing = []
    for item_code in items:
        qty = frappe.db.get_value(
            "Bin",
            {"item_code": item_code, "warehouse": store_warehouse},
            "actual_qty",
        ) or 0
        if qty <= 0:
            missing.append(item_code)

    if missing:
        frappe.throw(
            _(
                "Cannot import vehicle item installation. The following item(s) "
                "are not available in Store warehouse {0}:<br>{1}"
            ).format(store_warehouse, "<br>".join(missing))
        )


def _create_vehicle_import_stock_entry(items, store_warehouse, customer_warehouse, vehicle):
    company = frappe.db.get_value("Warehouse", store_warehouse, "company")
    if not company:
        frappe.throw(_("Company is not set on Store warehouse {0}.").format(store_warehouse))

    stock_entry = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Transfer",
        "purpose": "Material Transfer",
        "company": company,
        "from_warehouse": store_warehouse,
        "to_warehouse": customer_warehouse,
        "remarks": _("Auto-created from Vehicle data import for {0}").format(vehicle),
        "items": [
            {
                "item_code": item_code,
                "qty": 1,
                "s_warehouse": store_warehouse,
                "t_warehouse": customer_warehouse,
                "uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
                "stock_uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
                "conversion_factor": 1,
            }
            for item_code in items
        ],
    })

    # Set explicit local timezone posting date and time
    now_dt = frappe.utils.now_datetime()
    stock_entry.posting_date = now_dt.strftime("%Y-%m-%d")
    stock_entry.posting_time = now_dt.strftime("%H:%M:%S")

    try:
        stock_entry.insert(ignore_permissions=True)
        stock_entry.submit()
    except Exception as e:
        frappe.log_error(
            message=f"Failed to submit installation Stock Entry for vehicle {vehicle} items {items}: {str(e)}",
            title="Vehicle Import Stock Entry Failed"
        )


@frappe.whitelist()
def bulk_transfer_vehicle_items():
    """Transfer all installed vehicle items to their correct customer warehouse."""
    rows = frappe.db.sql("""
        SELECT
            vi.item,
            w.name AS customer_warehouse
        FROM `tabVehicle` v
        JOIN `tabVehicle Item` vi
            ON vi.parent = v.name AND vi.status = 'Installed'
        JOIN `tabWarehouse` w
            ON w.custom_customer_name = v.custom_customer AND w.disabled = 0
        WHERE v.custom_customer IS NOT NULL
          AND v.custom_customer != ''
          AND vi.item IS NOT NULL
          AND vi.item != ''
    """, as_dict=True)

    transferred = 0
    skipped_no_item = []

    for row in rows:
        if not frappe.db.exists("Item", row.item):
            skipped_no_item.append(row.item)
            continue
        update_item_warehouse(row.item, row.customer_warehouse)
        transferred += 1

    frappe.db.commit()
    return {
        "transferred": transferred,
        "skipped_no_warehouse": [],
        "skipped_no_item": skipped_no_item,
    }


def capture_pre_save_warehouses(doc, method=None):
    if _is_data_import(doc) or not doc.custom_customer or frappe.flags.in_job or doc.flags.updated_from_job_document:
        return

    # Validate that newly installed items are in the Store warehouse
    store_warehouse = _get_store_warehouse()


    if store_warehouse:
        installed_items, removed_items = get_installed_and_removed_items(doc)

        for item in installed_items:
            current_wh = frappe.db.get_value("Item", item, "custom_current_warehouse")
            # If the item is already in the customer's warehouse, it means it was already moved/installed, so skip validation.
            customer_warehouse = None
            if doc.custom_customer:
                customer_warehouse = frappe.db.get_value("Warehouse", {"custom_customer_name": doc.custom_customer, "company": global_stock_company()}, "name")

            if current_wh and customer_warehouse and current_wh == customer_warehouse:
                continue

            if current_wh and current_wh != store_warehouse :
                frappe.throw(
                    _("Item {0} is currently in warehouse {1}. It must be in {2} to be installed.")
                    .format(item, current_wh, store_warehouse)
                )

            # Check physical stock in Store warehouse
            actual_qty = frappe.db.get_value("Bin", {"item_code": item, "warehouse": store_warehouse}, "actual_qty") or 0
            if actual_qty <= 0:
                other_whs = frappe.db.get_all(
                    "Bin",
                    filters={"item_code": item, "actual_qty": (">", 0)},
                    pluck="warehouse"
                )
                if other_whs:
                    frappe.throw(
                        _("Item {0} is not available in Warehouse {1} (Current stock: 0). However, stock is available in: {2}. Please transfer it to {1} first.")
                        .format(item, store_warehouse, ", ".join(other_whs))
                    )
                else:
                    frappe.throw(
                        _("Item {0} is not available in Warehouse {1} (Current stock: 0). There is no stock available in any other warehouse. Please ensure you have stock in {1} before installing manually.")
                        .format(item, store_warehouse)
                    )

    doc.flags.pre_save_warehouses = {}
    for row in doc.get("custom_vehicle_item") or []:
        if row.item:
            current_wh = frappe.db.get_value("Item", row.item, "custom_current_warehouse")
            doc.flags.pre_save_warehouses[row.item] = current_wh


def handle_manual_installation_after_insert(doc, method=None):
    if _is_data_import(doc) or frappe.flags.in_job or doc.flags.updated_from_job_document:
        return
    _process_manual_stock_transfers(doc)


def handle_manual_installation_on_update(doc, method=None):
    if _is_data_import(doc) or frappe.flags.in_job or doc.flags.updated_from_job_document:
        return
    _process_manual_stock_transfers(doc)


def get_installed_and_removed_items(doc):
    before = doc.get_doc_before_save()

    # Map of item -> status in the current document
    current_items = {}
    for row in doc.get("custom_vehicle_item") or []:
        if row.item:
            current_items[row.item] = row.status

    # Map of item -> status in the previous document
    before_items = {}
    if before:
        for row in before.get("custom_vehicle_item") or []:
            if row.item:
                before_items[row.item] = row.status

    installed_items = []
    removed_items = []

    # Identify newly Installed items:
    for item, status in current_items.items():
        if status == "Installed":
            if before_items.get(item) != "Installed":
                installed_items.append(item)

    # Identify newly Removed items:
    for item, status in current_items.items():
        if status == "Removed" and before_items.get(item) == "Installed":
            removed_items.append(item)

    for item, status in before_items.items():
        if status == "Installed" and item not in current_items:
            removed_items.append(item)

    frappe.log_error(
        message=f"get_installed_and_removed_items: before: {before_items}, current: {current_items}, installed_items: {installed_items}, removed_items: {removed_items}",
        title="Vehicle Import Debug - Compare"
    )

    return installed_items, removed_items


def _process_manual_stock_transfers(doc):
    if not doc.custom_customer:
        return

    customer_warehouse = frappe.db.get_value(
        "Warehouse",
        {"custom_customer_name": doc.custom_customer, "disabled": 0, "company": global_stock_company()},
        "name",
    )
    if not customer_warehouse:
        return

    store_warehouse = _get_store_warehouse()
    if not store_warehouse:
        frappe.throw(_("Default Warehouse is not set in Stock Settings. Cannot complete manual transfer."))

    installed_items, removed_items = get_installed_and_removed_items(doc)

    # We will group stock entries by (from_warehouse, to_warehouse) to minimize number of documents
    transfers = {}  # key: (from_warehouse, to_warehouse), value: list of items

    # 1. Handle installed items
    pre_save_warehouses = getattr(doc.flags, "pre_save_warehouses", {}) or {}
    for item in installed_items:
        # Get the pre-save warehouse or query database/fallback to store warehouse
        from_wh = pre_save_warehouses.get(item) or frappe.db.get_value("Item", item, "custom_current_warehouse") or store_warehouse

        # If it's already in the customer warehouse, no transfer is needed
        if from_wh == customer_warehouse:
            continue

        key = (from_wh, customer_warehouse)
        if key not in transfers:
            transfers[key] = []
        transfers[key].append(item)

    # 2. Handle removed items
    for item in removed_items:
        # Get the actual current warehouse of the item
        current_wh = frappe.db.get_value("Item", item, "custom_current_warehouse") or customer_warehouse

        # If it's already in the target store warehouse, no transfer is needed
        if current_wh == store_warehouse:
            continue

        # Check if there is actual physical stock in the source warehouse to transfer
        actual_qty = frappe.db.get_value("Bin", {"item_code": item, "warehouse": current_wh}, "actual_qty") or 0
        if actual_qty <= 0:
            # No physical stock to transfer. Just update the field directly, skip stock entry.
            update_item_warehouse(item, store_warehouse)
            continue

        key = (current_wh, store_warehouse)
        if key not in transfers:
            transfers[key] = []
        transfers[key].append(item)

    # 3. Create and submit the Stock Entries
    for (from_wh, to_wh), items in transfers.items():
        if not items:
            continue
        _create_manual_stock_entry(items, from_wh, to_wh, doc.name)

    # 4. Update the item's custom_current_warehouse field for the transferred items
    for (from_wh, to_wh), items in transfers.items():
        for item in items:
            update_item_warehouse(item, to_wh)


def _create_manual_stock_entry(items, from_warehouse, to_warehouse, vehicle):
    company = frappe.db.get_value("Warehouse", from_warehouse, "company")
    if not company:
        company = frappe.db.get_value("Warehouse", to_warehouse, "company")
    if not company:
        company = frappe.db.get_single_value("Global Defaults", "default_company")
    if not company:
        frappe.throw(_("Company is not set on warehouse {0} or {1}.").format(from_warehouse, to_warehouse))

    stock_entry = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Transfer",
        "purpose": "Material Transfer",
        "company": company,
        "from_warehouse": from_warehouse,
        "to_warehouse": to_warehouse,
        "remarks": _("Auto-created from manual vehicle item update for {0}").format(vehicle),
        "items": [
            {
                "item_code": item_code,
                "qty": 1,
                "s_warehouse": from_warehouse,
                "t_warehouse": to_warehouse,
                "uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
                "stock_uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
                "conversion_factor": 1,
            }
            for item_code in items
        ],
    })

    # Set explicit local timezone posting date and time
    now_dt = frappe.utils.now_datetime()
    stock_entry.posting_date = now_dt.strftime("%Y-%m-%d")
    stock_entry.posting_time = now_dt.strftime("%H:%M:%S")

    try:
        stock_entry.insert(ignore_permissions=True)
        stock_entry.submit()
    except Exception as e:
        frappe.log_error(
            message=f"Failed to submit manual transfer Stock Entry for vehicle {vehicle} items {items}: {str(e)}",
            title="Vehicle Manual Stock Entry Failed"
        )


@frappe.whitelist()
def move_to_another_customer(vehicle_name, new_customer):
	if not vehicle_name or not new_customer:
		frappe.throw(_("Vehicle and New Customer are required."))

	doc = frappe.get_doc("Vehicle", vehicle_name)
	old_customer = doc.custom_customer

	if old_customer == new_customer:
		frappe.throw(_("New Customer cannot be the same as the current Customer."))

	# Find old customer warehouse and new customer warehouse
	old_customer_warehouse = None
	if old_customer:
		old_customer_warehouse = frappe.db.get_value(
			"Warehouse",
			{"custom_customer_name": old_customer, "disabled": 0, "company": global_stock_company()},
			"name"
		)

	new_customer_warehouse = frappe.db.get_value(
		"Warehouse",
		{"custom_customer_name": new_customer, "disabled": 0, "company": global_stock_company()},
		"name"
	)
	if not new_customer_warehouse:
		frappe.throw(_("Warehouse not found for the new customer {0}.").format(new_customer))

	# Find all installed items on this vehicle
	items_to_transfer = []
	for row in doc.get("custom_vehicle_item") or []:
		if row.status == "Installed" and row.item:
			items_to_transfer.append(row.item)

	if items_to_transfer:
		transfers = {}  # key: from_wh, value: list of items
		for item_code in items_to_transfer:
			actual_whs = frappe.db.get_all(
				"Bin",
				filters={"item_code": item_code, "actual_qty": (">", 0)},
				pluck="warehouse"
			)
			if actual_whs:
				from_wh = actual_whs[0]
			else:
				from_wh = old_customer_warehouse or _get_store_warehouse()

			if not from_wh:
				frappe.throw(_("Source warehouse not found for item {0}.").format(item_code))

			if from_wh == new_customer_warehouse:
				continue

			if from_wh not in transfers:
				transfers[from_wh] = []
			transfers[from_wh].append(item_code)

		for from_wh, items in transfers.items():
			if not items:
				continue

			company = frappe.db.get_value("Warehouse", from_wh, "company")
			if not company:
				company = frappe.db.get_value("Warehouse", new_customer_warehouse, "company")
			if not company:
				company = frappe.db.get_single_value("Global Defaults", "default_company")

			stock_entry = frappe.get_doc({
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"purpose": "Material Transfer",
				"company": company,
				"from_warehouse": from_wh,
				"to_warehouse": new_customer_warehouse,
				"remarks": _("Auto-created from manual vehicle item update for {0} (Moved to new customer {1})").format(vehicle_name, new_customer),
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"s_warehouse": from_wh,
						"t_warehouse": new_customer_warehouse,
						"uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
						"stock_uom": frappe.db.get_value("Item", item_code, "stock_uom") or "Nos",
						"conversion_factor": 1,
					}
					for item_code in items
				],
			})

			# Set explicit local timezone posting date and time
			now_dt = frappe.utils.now_datetime()
			stock_entry.posting_date = now_dt.strftime("%Y-%m-%d")
			stock_entry.posting_time = now_dt.strftime("%H:%M:%S")

			try:
				stock_entry.insert(ignore_permissions=True)
				stock_entry.submit()
			except Exception as e:
				frappe.log_error(
					message=f"Failed to submit Stock Entry during vehicle transfer for vehicle {vehicle_name} items {items}: {str(e)}",
					title="Vehicle Transfer Stock Entry Failed"
				)

			# Update item warehouses
			for item_code in items:
				update_item_warehouse(item_code, new_customer_warehouse)

	# Create Vehicle Transfer Log
	log = frappe.get_doc({
		"doctype": "Vehicle Transfer Log",
		"vehicle": vehicle_name,
		"customer": new_customer,
		"transfer_date": frappe.utils.today()
	})
	log.insert(ignore_permissions=True)

	# Update the customer on the vehicle
	doc.custom_customer = new_customer
	doc.save(ignore_permissions=True)
