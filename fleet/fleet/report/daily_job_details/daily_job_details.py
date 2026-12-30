# Copyright (c) 2026, XBarq Technologies and contributors
# For license information, please see license.txt

import frappe


def execute(filters=None):
    columns, data = [], []

    columns = get_columns(filters)
    data = get_data(filters)

    return columns, data


def append_value(existing_value, new_value):
    if new_value is None:
        return existing_value or ""

    new_value = str(new_value).strip()

    if not new_value:
        return existing_value or ""

    if existing_value:
        return f"{existing_value}, {new_value}"

    return new_value


def get_data(filters=None):
    filters = filters or {}
    conditions = ""

    if filters.get("from_date") and not filters.get("to_date"):
        conditions += """
            and (
                j.date >= %(from_date)s
                or j.creation_date >= %(from_date)s
                or j.in_review_date >= %(from_date)s
                or j.complete_date >= %(from_date)s
                or DATE(j.completed_on_technician) >= %(from_date)s
                or DATE(j.completed_on_support) >= %(from_date)s
            )
        """

    if filters.get("to_date") and not filters.get("from_date"):
        conditions += """
            and (
                j.date <= %(to_date)s
                or j.creation_date <= %(to_date)s
                or j.in_review_date <= %(to_date)s
                or j.complete_date <= %(to_date)s
                or DATE(j.completed_on_technician) <= %(to_date)s
                or DATE(j.completed_on_support) <= %(to_date)s
            )
        """

    if filters.get("from_date") and filters.get("to_date"):
        conditions += """
            and (
                j.date between %(from_date)s and %(to_date)s
                or j.creation_date between %(from_date)s and %(to_date)s
                or j.in_review_date between %(from_date)s and %(to_date)s
                or j.complete_date between %(from_date)s and %(to_date)s
                or DATE(j.completed_on_technician)
                    between %(from_date)s and %(to_date)s
                or DATE(j.completed_on_support)
                    between %(from_date)s and %(to_date)s
            )
        """

    if filters.get("customer"):
        conditions += " and ts.custom_customer = %(customer)s"

    if filters.get("technician"):
        conditions += " and j.assigned_technician = %(technician)s"

    if filters.get("vehicle"):
        conditions += " and j.vehicle_number = %(vehicle)s"

    if filters.get("status"):
        conditions += " and j.status = %(status)s"

    data = frappe.db.sql(
        """
        SELECT
            COALESCE(j.date, j.creation_date) as date_of_installation,
            COALESCE(j.in_review_date, DATE(j.completed_on_technician)) as in_review_date,
            COALESCE(j.complete_date, DATE(j.completed_on_support)) as complete_date,
            j.name as job,
            ts.custom_customer as customer,
            j.vehicle_number as vehicle_no,
            j.new_vehicle_number as new_vehicle_number,
            COALESCE(j.make, '') as make,
            COALESCE(j.model, '') as model,
            COALESCE(j.swap_make, '') as swap_make,
            COALESCE(j.swap_model, '') as swap_model,
            COALESCE(jitm.item, '') AS item,
            COALESCE(jitm.item_name, '') AS item_name,
            jitm.serial_no,
            COALESCE(jitm.installed_or_removed, '') AS installed_or_removed,
            COALESCE(jitm.item_type, '') AS item_type,
            COALESCE(jitm.removal_reason, '') AS removal_reason,
            j.task_type as job_type,
            j.status as status,
            j.technician_name as technician_name,
            j.completed_by_support as completed_by_support,
            COALESCE(NULLIF(u.full_name, ''), j.completed_by_support, '') as reviewer_name

        FROM
            `tabJob` j

        LEFT JOIN
            `tabJob Item` jitm
        ON
            jitm.parent = j.name

        JOIN
            `tabTask` ts
        ON
            ts.name = j.task

        LEFT JOIN
            `tabUser` u
        ON
            u.name = j.completed_by_support

        WHERE
            1 = 1
            {0}

        ORDER BY
            j.date DESC
        """.format(conditions),
        filters,
        as_dict=1,
        debug=0
    )

    # Fetch removal items from tabRemoval Items (for Removal jobs and any jobs using removal_items table)
    job_names = list({row.job for row in data if row.job})
    if job_names:
        removal_items = frappe.db.sql(
            """
            SELECT
                parent as job,
                COALESCE(item, '') as item, serial_no,
                COALESCE(item_name, '') as item_name,
                'Removed' as installed_or_removed,
                COALESCE(item_type, '') as item_type,
                COALESCE(removal_reason, '') as removal_reason
            FROM
                `tabRemoval Items`
            WHERE
                parent in %(job_names)s
            """,
            {"job_names": job_names},
            as_dict=1
        )
        if removal_items:
            job_meta_map = {}
            for r in data:
                if r.job and r.job not in job_meta_map:
                    job_meta_map[r.job] = r

            for ri in removal_items:
                base = job_meta_map.get(ri.job)
                if not base:
                    continue
                data.append(frappe._dict({
                    "date_of_installation": base.date_of_installation,
                    "in_review_date": base.in_review_date,
                    "complete_date": base.complete_date,
                    "job": ri.job,
                    "customer": base.customer,
                    "vehicle_no": base.vehicle_no,
                    "new_vehicle_number": base.new_vehicle_number,
                    "make": base.make,
                    "model": base.model,
                    "swap_make": base.swap_make,
                    "swap_model": base.swap_model,
                    "item": ri.item, "serial_no": ri.serial_no,
                    "item_name": ri.item_name,
                    "installed_or_removed": "Removed",
                    "item_type": ri.item_type,
                    "removal_reason": ri.removal_reason,
                    "job_type": base.job_type,
                    "status": base.status,
                    "technician_name": base.technician_name,
                    "completed_by_support": base.completed_by_support,
                    "reviewer_name": base.reviewer_name,
                }))

    # =========================================================
    # EXISTING JOB ITEM DETAILS
    # =========================================================

    sim_nos = list({
        row.item
        for row in data
        if row.item and row.item_type == "SIM"
    })

    gps_nos = list({
        row.item
        for row in data
        if row.item and row.item_type == "GPS Device"
    })

    item_details = {}

    if sim_nos:
        item_details = {
            i.name: i
            for i in frappe.get_all(
                "Item",
                {
                    "name": ["in", sim_nos]
                },
                [
                    "name",
                    "custom_sim_type",
                    "custom_serial_no",
                    "item_name"
                ]
            )
        }

    gps_item_details = {}

    if gps_nos:
        gps_item_details = {
            i.name: i.custom_imei_no
            for i in frappe.get_all(
                "Item",
                {
                    "name": ["in", gps_nos]
                },
                [
                    "name",
                    "custom_imei_no"
                ]
            )
        }

    # =========================================================
    # BUILD EXISTING REPORT DATA
    # =========================================================

    final_data = {}
    installed_items_by_job = {}
    removed_items_by_job = {}

    for row in data:

        temp_row = final_data.get(row.job) or {
            "date_of_installation": row.date_of_installation,
            "in_review_date": row.in_review_date,
            "complete_date": row.complete_date,
            "job": row.job,
            "customer": row.customer,
            "vehicle_no": row.vehicle_no,
            "brand": row.make or "",
            "model": row.model or "",
            "job_type": row.job_type,
            "technician_name": row.technician_name,
            "reviewer_name": row.reviewer_name or row.completed_by_support or "",
            "completed_by_support": row.completed_by_support or "",
            "status": row.status,

            # Existing Installed
            "gps_imei_no": "",
            "sim_no": "",
            "type": "",
            "accessories": "",

            # Existing Removed
            "removed_gps_imei_no": "",
            "removed_sim_no": "",
            "removed_type": "",
            "removed_accessories": "",
            "removal_reason": "",

            # New Vehicle / Swap
            "new_vehicle_number": (
                row.new_vehicle_number
                if row.job_type == "Swap"
                else ""
            ),
            "new_vehicle_brand": (
                row.swap_make
                if row.job_type == "Swap"
                else ""
            ),
            "new_vehicle_model": (
                row.swap_model
                if row.job_type == "Swap"
                else ""
            ),
            "new_vehicle_gps_imei_no": "",
            "new_vehicle_sim_no": "",
            "new_vehicle_type": "",
            "new_vehicle_accessories": "",
        }

        # Fallback Brand and Model from Vehicle if not set on Job
        if row.vehicle_no and (not temp_row.get("brand") or not temp_row.get("model")):
            v_data = frappe.db.get_value("Vehicle", row.vehicle_no, ["make", "model"], as_dict=True) or {}
            if not temp_row.get("brand") and v_data.get("make"):
                temp_row["brand"] = v_data.get("make")
            if not temp_row.get("model") and v_data.get("model"):
                temp_row["model"] = v_data.get("model")

        if row.get("removal_reason"):
            existing_reasons = (temp_row.get("removal_reason") or "").split(", ")
            if row.get("removal_reason") not in existing_reasons:
                temp_row["removal_reason"] = append_value(
                    temp_row.get("removal_reason"),
                    row.get("removal_reason")
                )

        if not row.item:
            final_data[row.job] = temp_row
            continue

        # =====================================================
        # EXISTING REMOVED ITEMS
        # =====================================================

        if (
            row.installed_or_removed == "Removed"
            or (
                row.job_type == "Removal"
                and row.installed_or_removed != "Installed"
            )
        ):
            removed_items_by_job.setdefault(row.job, set()).add((row.item, row.get("serial_no") or None))

            # -------------------------------------------------
            # GPS REMOVED
            # -------------------------------------------------

            if row.item_type == "GPS Device":

                gps_imei = (
                    gps_item_details.get(row.item)
                    or ""
                )

                temp_row["removed_gps_imei_no"] = append_value(
                    temp_row.get("removed_gps_imei_no"),
                    gps_imei
                )

            # -------------------------------------------------
            # SIM REMOVED
            # -------------------------------------------------

            elif row.item_type == "SIM":

                item_detail = item_details.get(row.item)

                if item_detail:

                    custom_sim_type = (
                        item_detail.get("custom_sim_type")
                        or ""
                    )

                    sim_serial = (
                        item_detail.get("custom_serial_no")
                        or ""
                    ).strip() or row.item_name

                    temp_row["removed_sim_no"] = append_value(
                        temp_row.get("removed_sim_no"),
                        sim_serial
                    )

                    temp_row["removed_type"] = append_value(
                        temp_row.get("removed_type"),
                        custom_sim_type
                    )

            # -------------------------------------------------
            # ACCESSORIES REMOVED
            # -------------------------------------------------

            else:

                temp_row["removed_accessories"] = append_value(
                    temp_row.get("removed_accessories"),
                    accessory_label(row.item_name, row.get("serial_no"))
                )

        # =====================================================
        # EXISTING INSTALLED ITEMS
        #
        # IMPORTANT:
        # This remains exactly for the Item Installed/Removed
        # table. Swap's New Vehicle Items are handled
        # separately below from job.items.
        # =====================================================

        else:
            installed_items_by_job.setdefault(row.job, set()).add((row.item, row.get("serial_no") or None))

            # -------------------------------------------------
            # GPS INSTALLED
            # -------------------------------------------------

            if row.item_type == "GPS Device":

                gps_imei = (
                    gps_item_details.get(row.item)
                    or ""
                )

                temp_row["gps_imei_no"] = append_value(
                    temp_row.get("gps_imei_no"),
                    gps_imei
                )

            # -------------------------------------------------
            # SIM INSTALLED
            # -------------------------------------------------

            elif row.item_type == "SIM":

                item_detail = item_details.get(row.item)

                if item_detail:

                    custom_sim_type = (
                        item_detail.get("custom_sim_type")
                        or ""
                    )

                    sim_serial = (
                        item_detail.get("custom_serial_no")
                        or ""
                    ).strip() or row.item_name

                    temp_row["sim_no"] = append_value(
                        temp_row.get("sim_no"),
                        sim_serial
                    )

                    temp_row["type"] = append_value(
                        temp_row.get("type"),
                        custom_sim_type
                    )

            # -------------------------------------------------
            # ACCESSORIES INSTALLED
            # -------------------------------------------------

            else:

                temp_row["accessories"] = append_value(
                    temp_row.get("accessories"),
                    accessory_label(row.item_name, row.get("serial_no"))
                )

        final_data[row.job] = temp_row

    # =========================================================
    # SWAP JOB - NEW VEHICLE ITEMS
    #
    # IMPORTANT:
    #
    # This is the separate "Items" table shown under
    # "New Vehicle Details".
    #
    # Every item in this table is ALWAYS considered installed
    # on the NEW VEHICLE.
    #
    # We DO NOT check installed_or_removed here.
    # =========================================================

    swap_jobs = [
        job_name
        for job_name, row in final_data.items()
        if row.get("job_type") == "Swap"
    ]

    for job_name in swap_jobs:

        temp_row = final_data[job_name]

        job_doc = frappe.get_doc("Job", job_name)

        if getattr(job_doc, "swap_make", None) and not temp_row.get("new_vehicle_brand"):
            temp_row["new_vehicle_brand"] = job_doc.swap_make
        if getattr(job_doc, "swap_model", None) and not temp_row.get("new_vehicle_model"):
            temp_row["new_vehicle_model"] = job_doc.swap_model

        new_vehicle_items = job_doc.get("items") or []

        for item_row in new_vehicle_items:

            # Screenshot:
            # Label = Items
            #
            # First try "items".
            # Fallbacks are kept so the report doesn't break
            # if the child field internally uses item/item_code.
            item_code = (
                item_row.get("items")
                or item_row.get("item")
                or item_row.get("item_code")
            )

            item_type = (
                item_row.get("item_type")
                or ""
            )

            item_name = (
                item_row.get("item_name")
                or item_code
                or ""
            )

            if not item_code:
                continue

            # =================================================
            # NEW VEHICLE GPS
            # =================================================

            if item_type == "GPS Device":

                gps_imei_no = frappe.db.get_value(
                    "Item",
                    item_code,
                    "custom_imei_no"
                ) or ""

                temp_row[
                    "new_vehicle_gps_imei_no"
                ] = append_value(
                    temp_row.get(
                        "new_vehicle_gps_imei_no"
                    ),
                    gps_imei_no
                )

            # =================================================
            # NEW VEHICLE SIM
            # =================================================

            elif item_type == "SIM":

                sim_data = frappe.db.get_value(
                    "Item",
                    item_code,
                    ["custom_sim_type", "custom_serial_no"],
                    as_dict=True
                ) or {}

                sim_type = sim_data.get("custom_sim_type") or ""
                sim_serial = (sim_data.get("custom_serial_no") or "").strip() or item_name

                temp_row[
                    "new_vehicle_sim_no"
                ] = append_value(
                    temp_row.get(
                        "new_vehicle_sim_no"
                    ),
                    sim_serial
                )

                temp_row[
                    "new_vehicle_type"
                ] = append_value(
                    temp_row.get(
                        "new_vehicle_type"
                    ),
                    sim_type
                )

            # =================================================
            # NEW VEHICLE ACCESSORIES
            # =================================================

            else:

                temp_row[
                    "new_vehicle_accessories"
                ] = append_value(
                    temp_row.get(
                        "new_vehicle_accessories"
                    ),
                    accessory_label(item_name, item_row.get("serial_no"))
                )

        final_data[job_name] = temp_row

    # =========================================================
    # VEHICLE AVAILABLE INSTALLED ITEMS (ALL JOB TYPES)
    #
    # Populate untouched/available items currently installed
    # on the vehicle into the Installed columns across all job types.
    # =========================================================

    jobs_with_vehicle = [
        job_name
        for job_name, row in final_data.items()
        if row.get("vehicle_no")
    ]

    if jobs_with_vehicle:
        vehicles_list = list({
            final_data[j]["vehicle_no"]
            for j in jobs_with_vehicle
            if final_data[j].get("vehicle_no")
        })

        if vehicles_list:
            vehicle_installed_rows = frappe.db.get_all(
                "Vehicle Item",
                filters={
                    "parent": ["in", vehicles_list],
                    "status": "Installed"
                },
                fields=["parent", "item", "item_type", "serial_no"]
            )

            v_item_codes = list({
                vi.item for vi in vehicle_installed_rows if vi.item
            })

            v_item_data = {}
            if v_item_codes:
                v_item_data = {
                    i.name: i
                    for i in frappe.get_all(
                        "Item",
                        filters={"name": ["in", v_item_codes]},
                        fields=["name", "item_name", "custom_imei_no", "custom_sim_type", "custom_serial_no"]
                    )
                }

            vehicle_items_by_veh = {}
            for vi in vehicle_installed_rows:
                vehicle_items_by_veh.setdefault(vi.parent, []).append(vi)

            for job_name in jobs_with_vehicle:
                temp_row = final_data[job_name]
                veh = temp_row.get("vehicle_no")
                if not veh or veh not in vehicle_items_by_veh:
                    continue

                already_installed = installed_items_by_job.setdefault(job_name, set())
                removed_in_job = removed_items_by_job.get(job_name, set())

                for vi in vehicle_items_by_veh[veh]:
                    if not vi.item:
                        continue
                    key = (vi.item, vi.serial_no or None)
                    if key in already_installed or key in removed_in_job:
                        continue

                    already_installed.add(key)

                    it_meta = v_item_data.get(vi.item) or {}
                    it_name = accessory_label(it_meta.get("item_name") or vi.item, vi.serial_no)

                    if vi.item_type == "GPS Device":
                        gps_imei = it_meta.get("custom_imei_no") or vi.item
                        existing_imeis = (temp_row.get("gps_imei_no") or "").split(", ")
                        if gps_imei not in existing_imeis:
                            temp_row["gps_imei_no"] = append_value(
                                temp_row.get("gps_imei_no"),
                                gps_imei
                            )
                    elif vi.item_type == "SIM":
                        sim_serial = (it_meta.get("custom_serial_no") or "").strip() or it_name
                        existing_sims = (temp_row.get("sim_no") or "").split(", ")
                        if sim_serial not in existing_sims:
                            temp_row["sim_no"] = append_value(
                                temp_row.get("sim_no"),
                                sim_serial
                            )
                            temp_row["type"] = append_value(
                                temp_row.get("type"),
                                it_meta.get("custom_sim_type") or ""
                            )
                    else:
                        existing_accs = (temp_row.get("accessories") or "").split(", ")
                        if it_name not in existing_accs:
                            temp_row["accessories"] = append_value(
                                temp_row.get("accessories"),
                                it_name
                            )

    return list(final_data.values())


def get_columns(filters=None):

    return [
        {
            "label": "JOB",
            "fieldname": "job",
            "fieldtype": "Link",
            "options": "Job",
            "width": 200
        },
        {
            "label": "CREATION DATE",
            "fieldname": "date_of_installation",
            "fieldtype": "Date",
            "width": 180
        },
        {
            "label": "REVIEW DATE",
            "fieldname": "in_review_date",
            "fieldtype": "Date",
            "width": 150
        },
        {
            "label": "COMPLETE DATE",
            "fieldname": "complete_date",
            "fieldtype": "Date",
            "width": 150
        },
        {
            "label": "CUSTOMER",
            "fieldname": "customer",
            "fieldtype": "Data",
            "width": 200
        },
        {
            "label": "VEHICLE NO",
            "fieldname": "vehicle_no",
            "fieldtype": "Link",
            "options": "Vehicle",
            "width": 120
        },
        {
            "label": "BRAND",
            "fieldname": "brand",
            "fieldtype": "Data",
            "width": 120
        },
        {
            "label": "MODEL",
            "fieldname": "model",
            "fieldtype": "Data",
            "width": 120
        },
        {
            "label": "STATUS",
            "fieldname": "status",
            "fieldtype": "Data",
            "width": 120
        },
        {
            "label": "JOB TYPE",
            "fieldname": "job_type",
            "fieldtype": "Data",
            "width": 150
        },

        # =====================================================
        # INSTALLED
        # =====================================================

        {
            "label": "GPS IMEI NO",
            "fieldname": "gps_imei_no",
            "fieldtype": "Data",
            "width": 200
        },
        {
            "label": "SIM SERIAL NUMBER",
            "fieldname": "sim_no",
            "fieldtype": "Data",
            "width": 180
        },
        {
            "label": "TYPE",
            "fieldname": "type",
            "fieldtype": "Data",
            "width": 100
        },
        {
            "label": "ACCESSORIES",
            "fieldname": "accessories",
            "fieldtype": "Data",
            "width": 250
        },

        # =====================================================
        # REMOVED
        # =====================================================

        {
            "label": "GPS IMEI NO (Removed)",
            "fieldname": "removed_gps_imei_no",
            "fieldtype": "Data",
            "width": 200
        },
        {
            "label": "SIM SERIAL NUMBER (Removed)",
            "fieldname": "removed_sim_no",
            "fieldtype": "Data",
            "width": 180
        },
        {
            "label": "TYPE (Removed)",
            "fieldname": "removed_type",
            "fieldtype": "Data",
            "width": 100
        },
        {
            "label": "ACCESSORIES (Removed)",
            "fieldname": "removed_accessories",
            "fieldtype": "Data",
            "width": 250
        },
        {
            "label": "REMOVAL REASON",
            "fieldname": "removal_reason",
            "fieldtype": "Data",
            "width": 200
        },

        # =====================================================
        # NEW VEHICLE - SWAP
        # =====================================================

        {
            "label": "NEW VEHICLE",
            "fieldname": "new_vehicle_number",
            "fieldtype": "Link",
            "options": "Vehicle",
            "width": 150
        },
        {
            "label": "NEW VEHICLE BRAND",
            "fieldname": "new_vehicle_brand",
            "fieldtype": "Data",
            "width": 150
        },
        {
            "label": "NEW VEHICLE MODEL",
            "fieldname": "new_vehicle_model",
            "fieldtype": "Data",
            "width": 150
        },
        {
            "label": "NEW VEHICLE GPS IMEI NO",
            "fieldname": "new_vehicle_gps_imei_no",
            "fieldtype": "Data",
            "width": 220
        },
        {
            "label": "NEW VEHICLE SIM SERIAL NUMBER",
            "fieldname": "new_vehicle_sim_no",
            "fieldtype": "Data",
            "width": 200
        },
        {
            "label": "NEW VEHICLE TYPE",
            "fieldname": "new_vehicle_type",
            "fieldtype": "Data",
            "width": 160
        },
        {
            "label": "NEW VEHICLE ACCESSORIES",
            "fieldname": "new_vehicle_accessories",
            "fieldtype": "Data",
            "width": 250
        },

        # =====================================================
        # TECHNICIAN & REVIEWER
        # =====================================================

        {
            "label": "TECHNICIAN NAME",
            "fieldname": "technician_name",
            "fieldtype": "Link",
            "options": "Employee",
            "width": 200
        },
        {
            "label": "REVIEWER NAME",
            "fieldname": "reviewer_name",
            "fieldtype": "Data",
            "width": 200
        }
    ]

def accessory_label(name, serial):
    if serial and frappe.has_permission("Serial No", "read", doc=serial):
        return f"{name} ({serial})"
    return name
