from fleet.custom_py.accessory_units import SERIES, expand_serial_rows, job_options, whole_item_filter
from fleet.custom_py.warehouse_company import global_stock_company
from erpnext.patches.v11_0 import move_item_defaults_to_child_table_for_multicompany
from fleet.apis.list_filter_utils import apply_screen_filters, apply_screen_sort

"""Job APIs for the Fleet Administrator interface.

Install as fleet/apis/job.py. Existing technician APIs are not modified.

"""

import json

import frappe

from frappe import _

from frappe.utils import cint, get_url, today

from fleet.apis._helpers import require_login

from fleet.v2 import task_v2

ADMIN_ROLE = "Administrator"

def require_admin():

    require_login()

    if not {ADMIN_ROLE, "Administrator Application"}.intersection(frappe.get_roles(frappe.session.user)):

        frappe.throw(_("Only Admin can perform this action."), frappe.PermissionError)

@frappe.whitelist(methods=["POST"])
def fleet_job_action_v2(**kwargs):

    return action_v2(**kwargs)

DIRECTIONS = {

    'Installation': ('Installed',),

    'Checkup': ('Installed', 'Removed'),

    'Removal': ('Removed',),

    'Accessory': ('Installed',),

    'Re-Installation': ('Installed',),

}

def _admin():

    if frappe.session.user == 'Guest' or not {'Administrator', 'Administrator Application'}.intersection(frappe.get_roles(frappe.session.user)):

        frappe.throw(_('Only Administrator can perform this action.'), frappe.PermissionError)

@frappe.whitelist()
def mark_job_done(name: str, done_comment: str) -> dict:

    """

    Deprecated — use job_action(action="done", comment=...) instead.

    Kept for backward compatibility.

    """

    return job_action(job=name, action="done", comment=done_comment)

def _error(http_status: int, code: str, message: str, data=None) -> dict:

    frappe.local.response["http_status_code"] = http_status

    resp = {

        "status": "error",

        "code": code,

        "message": message

    }

    if data is not None:

        resp["data"] = data

    return resp

@frappe.whitelist()
def job_action(job: str, action: str, comment: str = None, hold_until_date: str = None) -> dict:

    """

    POST /api/method/fleet.v2.task_v2.job_action

    Headers:

        Cookie: sid=<logged_in_user_sid>

    Body:

        job             — job name (e.g. JOB-2026-03-000001)

        action          — "done" | "hold" | "reopen"

        comment         — required when action is "done" or "hold"

        hold_until_date — optional (defaults automatically to now + 24 hours)

    Technician-facing actions only. Support handles hold/complete/cancel.

    Transitions:

        hold   : Pending / In Progress → On Hold for 24 hours (comment required)

        done   : Pending / On Hold → In Review  (comment required)

        reopen : On Hold → Pending

    """

    if not job:

        return _error(400, "MISSING_PARAMS", "job is required.")

    if action not in ("done", "hold", "reopen"):

        return _error(400, "INVALID_PARAMS", "action must be 'done', 'hold', or 'reopen'.")

    if action in ("done", "hold") and not comment:

        return _error(400, "MISSING_PARAMS", f"comment is required when action is '{action}'.")

    from fleet.fleet.doctype.job.job import job_action as _job_action

    try:

        result = _job_action(job=job, action=action, comment=comment, hold_until_date=hold_until_date)

    except frappe.ValidationError as e:

        return _error(400, "VALIDATION_ERROR", str(e))

    return {"status": "success", **result}

@frappe.whitelist(methods=["POST"])
def action_v2(name=None, job_name=None, action=None, **kwargs):

    require_login()

    name = (name or job_name or frappe.form_dict.get("name") or frappe.form_dict.get("job_name") or "").strip()

    action = (action or frappe.form_dict.get("action") or "").strip().lower()

    if not name:

        frappe.throw("name is required")

    if action not in ("hold", "complete", "cancel", "reassign","done"):

        frappe.throw("action must be hold, complete, cancel, or reassign")

    job = frappe.get_doc("Job", name)

    payload = {}

    if action == "hold":

        payload["status"] = "On Hold"

        if frappe.form_dict.get("hold_comment") is not None:

            payload["hold_comment"] = frappe.form_dict.get("hold_comment")

        if frappe.form_dict.get("hold_until") is not None:

            payload["hold_until"] = frappe.form_dict.get("hold_until")

    elif action == "complete":

        payload["status"] = "Completed"

        if frappe.form_dict.get("completion_comment") is not None:

            payload["completion_comment"] = frappe.form_dict.get("completion_comment")

    elif action == "cancel":

        payload["status"] = "Cancelled"

    elif action == "reassign":

        tech = (frappe.form_dict.get("assigned_technician") or "").strip()

        if not tech:

            frappe.throw("assigned_technician is required for reassign")

        payload["assigned_technician"] = tech

    elif action == "done":

        if frappe.form_dict.get("done_comment") is not None:

            payload["done_comment"] = frappe.form_dict.get("done_comment")

    job.update(payload)

    job.save()

    return {"ok": True, "name": job.name, "status": job.status, "action": action}

def _arg(key, default=None):

    return frappe.form_dict.get(key, default)

def _json(value, field):

    if isinstance(value, str):

        try:

            value = json.loads(value)

        except (TypeError, ValueError):

            frappe.throw(_('Invalid JSON in {0}').format(field))

    return value

def _rows(value, field):

    value = _json(value, field)

    if not isinstance(value, list):

        frappe.throw(_('{0} must be a list').format(field))

    if not all(isinstance(row, dict) for row in value):

        frappe.throw(_('{0} must contain objects').format(field))

    return value

def _fields(doctype):

    return {f.fieldname for f in frappe.get_meta(doctype).fields}

def _warehouse_for_technician(employee):

    if not employee:

        return None

    return frappe.db.get_value('Warehouse', {'custom_employee': employee, 'disabled': 0, "company": global_stock_company()}, 'name')

def _warehouse_for_customer(customer):

    if not customer:

        return None

    return frappe.db.get_value('Warehouse', {'custom_customer_name': customer, 'disabled': 0, "company": global_stock_company()}, 'name')

def _check_vehicle(number, customer, task_type):

    if not number:

        return None

    number = str(number).replace(' ', '').upper()

    vehicle = frappe.db.get_value('Vehicle', number, ['name', 'custom_customer', 'make', 'model', 'color', 'custom_vehicle_type'], as_dict=True)

    if task_type == 'Installation' and vehicle:

        frappe.throw(_('Installation requires a new vehicle number.'))

    if task_type != 'Installation' and not vehicle:

        frappe.throw(_('Vehicle {0} does not exist.').format(number))

    if vehicle and customer and vehicle.custom_customer != customer:

        frappe.throw(_('Vehicle belongs to another customer.'))

    return vehicle

def _item_details(code):

    item = frappe.db.get_value('Item', code, ['name', 'item_name', 'custom_item_type', 'brand', 'disabled'], as_dict=True)

    if not item or cint(item.disabled):

        frappe.throw(_('Item {0} is missing or disabled.').format(code))

    return item

def _set_items(job, rows):

    allowed = DIRECTIONS.get(job.task_type, ('Installed', 'Removed'))

    warehouse = job.get('technician_warehouse')

    vehicle = (job.vehicle_number or '').replace(' ', '').upper()

    existing = {r.item for r in (job.get('item_installed_removed') or []) if r.item}

    seen = set()

    prepared = []

    permitted_fields = _fields('Job Item')

    for row in rows:

        code = row.get('item') or row.get('item_code')

        direction = row.get('installed_or_removed')

        if not code or direction not in allowed:

            frappe.throw(_('Item and a valid installed_or_removed are required. Allowed: {0}').format(', '.join(allowed)))

        key = (code, row.get("serial_no") or None)
        if key in seen:

            frappe.throw(_('Duplicate item: {0}').format(code))

        seen.add(key)

        item = _item_details(code)

        if direction == 'Installed' and job.task_type != 'Re-Installation':

            if not warehouse:

                frappe.throw(_('Technician warehouse is required to install items.'))

            qty = frappe.db.get_value('Bin', {'item_code': code, 'warehouse': warehouse}, 'actual_qty') or 0

            if qty <= 0:

                frappe.throw(_('Item {0} is not available in technician warehouse.').format(code))

            other = frappe.db.sql(f'''SELECT ji.parent FROM `tabJob Item` ji

                INNER JOIN `tabJob` j ON j.name = ji.parent

                WHERE ji.item=%s {whole_item_filter("Job Item")} AND ji.installed_or_removed='Installed'

                AND ji.parent!=%s AND j.status NOT IN ('Cancelled','Completed') LIMIT 1''', (code, job.name), as_dict=True)

            if other:

                frappe.throw(_('Item {0} is selected in another active job.').format(code))

            pending = frappe.db.sql(f'''SELECT mt.name FROM `tabMaterial Transfer Item` mti

                INNER JOIN `tabMaterial Transfer` mt ON mt.name=mti.parent

                WHERE mti.item=%s {whole_item_filter("Material Transfer Item")} AND mt.source=%s

                AND mt.workflow_state='Approval Pending' AND mt.docstatus<2 LIMIT 1''', (code, warehouse), as_dict=True)

            if pending:

                frappe.throw(_('Item {0} is in an approval-pending transfer.').format(code))

        if direction == 'Removed' or (job.task_type == 'Re-Installation' and not row.get('serial_no')):

            installed = frappe.db.exists('Vehicle Item', {'parent': vehicle, 'item': code, 'status': 'Installed'})

            if not installed:

                frappe.throw(_('Item {0} is not installed on vehicle {1}.').format(code, vehicle))

        data = {'item': code, 'installed_or_removed': direction, 'item_name': item.item_name,

                'item_type': item.custom_item_type, 'brand': item.brand}

        for extra in ('serial_no', 'replace_against_serial_no', 'destination', 'removal_reason', 'replace_against', 'replaced_item', 'is_chargeable', 'chargeable_reason', 'chargeable_reason_description'):

            if extra in row and extra in permitted_fields:

                data[extra] = row[extra]

        prepared.append({k: v for k, v in data.items() if k in permitted_fields})

    job.set('item_installed_removed', [])

    for data in prepared:

        job.append('item_installed_removed', data)

@frappe.whitelist(methods=["GET", "POST"])
def get_job_item_options(job=None, direction=None):

    _admin()

    job = _arg("job", job) or _arg("name")

    direction = _arg("direction", direction)

    if not job:

        frappe.throw(_("job is required."))

    doc = frappe.get_doc("Job", job)

    task_type = doc.task_type or ""

    extra_fields = {

        "GPS Device": "custom_imei_no",

        "SIM": "custom_sim_type",

        "Fuel Sensor": "custom_sensor_unique_number",

        "Temperature": "custom_temperature_serial_number",

        "Dashcam": "custom_dashcam_unique_number",

    }

    icons = {

        r.name: r.icon

        for r in frappe.get_all(

            "Item Type",

            fields=["name", "icon"]

        )

    }

    def group_items(rows):

        groups = {}

        for row in rows:

            item_type = row.get("item_type") or "Uncategorized"

            if item_type not in groups:

                groups[item_type] = {

                    "item_type": item_type,

                    "icon": icons.get(item_type),

                    "total_qty": 0,

                    "items": [],

                }

            groups[item_type]["total_qty"] += 1

            groups[item_type]["items"].append(row)

        return list(groups.values())

    def format_items(rows, selected=None):

        selected = selected or set()

        result = []

        for r in rows:

            data = {

                "item": r.item,

                "item_name": r.item_name,

                "item_type": r.item_type,

                "brand": r.brand,

                "selected": r.item in selected,

            }

            if r.get("serial_no"):
                data["serial_no"] = r.serial_no

            if "qty" in r:

                data["qty"] = r.qty

            extra = extra_fields.get(r.item_type)

            if extra:

                data[extra] = r.get(extra)

            result.append(data)

        return result

    def get_warehouse_items(warehouse, selected=None):

        if not warehouse:

            return []

        selected = selected or set()

        rows = frappe.db.sql(

            f"""

            SELECT

                i.name AS item,

                i.item_name,

                i.custom_item_type AS item_type,

                i.brand,

                i.custom_imei_no,

                i.custom_sim_type,

                i.custom_sensor_unique_number,

                i.custom_temperature_serial_number,

                i.custom_dashcam_unique_number,

                b.actual_qty AS qty,

                i.custom_is_locked

            FROM `tabBin` b

            INNER JOIN `tabItem` i

                ON i.name = b.item_code

            WHERE b.warehouse = %(warehouse)s

              AND b.actual_qty > 0

              AND i.disabled = 0

              AND COALESCE(i.custom_is_locked, 0) = 0

              AND NOT EXISTS (

                  SELECT 1

                  FROM `tabJob Item` ji

                  INNER JOIN `tabJob` j

                      ON j.name = ji.parent

                  WHERE ji.item = i.name {whole_item_filter("Job Item")}

                    AND ji.installed_or_removed = 'Installed'

                    AND j.name != %(job)s

                    AND j.status NOT IN ('Cancelled', 'Completed')

              )

              AND NOT EXISTS (

                  SELECT 1

                  FROM `tabMaterial Transfer Item` mti

                  INNER JOIN `tabMaterial Transfer` mt

                      ON mt.name = mti.parent

                  WHERE mti.item = i.name {whole_item_filter("Material Transfer Item")}

                    AND mt.source = %(warehouse)s

                    AND mt.workflow_state = 'Approval Pending'

                    AND mt.docstatus < 2

              )

            ORDER BY i.custom_item_type, i.item_name

            """,

            {

                "warehouse": warehouse,

                "job": doc.name,

            },

            as_dict=True,

        )

        from fleet.custom_py.accessory_units import warehouse_serials

        serials = warehouse_serials(warehouse, rows, job=doc)
        result = format_items(rows, selected)
        for item in result:
            if item["item"] in serials:
                item["serial_nos"] = serials[item["item"]]
        return result

    def get_vehicle_items(selected=None):

        vehicle_number = (

            (doc.vehicle_number or "")

            .replace(" ", "")

            .upper()

            .strip()

        )

        if not vehicle_number:

            frappe.throw(_("Vehicle number is required."))

        vehicle = frappe.db.get_value(

            "Vehicle",

            vehicle_number,

            ["name", "custom_customer"],

            as_dict=True,

        )

        if not vehicle:

            frappe.throw(

                _("Vehicle {0} not found.").format(vehicle_number)

            )

        if (

            vehicle.custom_customer

            and doc.customer

            and vehicle.custom_customer != doc.customer

        ):

            frappe.throw(

                _("Vehicle belongs to another customer.")

            )

        rows = frappe.db.sql(

            """

            SELECT

                vi.item, vi.serial_no,

                i.item_name,

                COALESCE(

                    vi.item_type,

                    i.custom_item_type

                ) AS item_type,

                i.brand,

                i.custom_imei_no,

                i.custom_sim_type,

                i.custom_sensor_unique_number,

                i.custom_temperature_serial_number,

                i.custom_dashcam_unique_number

            FROM `tabVehicle Item` vi

            INNER JOIN `tabItem` i

                ON i.name = vi.item

            WHERE vi.parent = %(vehicle)s

              AND vi.status = 'Installed'

              AND i.disabled = 0

            ORDER BY vi.idx ASC

            """,

            {"vehicle": vehicle.name},

            as_dict=True,

        )

        return format_items(rows, selected)

    selected_installed = {

        r.item

        for r in doc.get("item_installed_removed") or []

        if r.item and r.installed_or_removed == "Installed"

    }

    selected_removed = {

        r.item

        for r in doc.get("item_installed_removed") or []

        if r.item and r.installed_or_removed == "Removed"

    }

    warehouse = (

        doc.get("technician_warehouse")

        or _warehouse_for_technician(doc.assigned_technician)

    )

    if task_type == "Swap":

        swap_rows = doc.get("items") or []

        old_to_new = {

            r.items

            for r in swap_rows

            if r.items and r.source == "Old Vehicle"

        }

        technician_selected = {

            r.items

            for r in swap_rows

            if r.items and r.source == "Technician"

        }

        vehicle_items = get_vehicle_items()

        for item in vehicle_items:

            item["move_to"] = (

                "New Vehicle"

                if item["item"] in old_to_new

                else "My Assets"

            )

            item["move_to_options"] = [

                "My Assets",

                "New Vehicle",

            ]

        technician_items = get_warehouse_items(

            warehouse,

            technician_selected,

        )

        return {

            "status": "success",

            "job_type": "Swap",

            "vehicle": {

                "vehicle_number": doc.vehicle_number,

                "move_to_options": [

                    "My Assets",

                    "New Vehicle",

                ],

                "groups": group_items(vehicle_items),

            },

            "technician": {

                "warehouse": warehouse,

                "groups": group_items(technician_items),

            },

        }

    if task_type == "Re-Installation":

        items = [row for row in get_vehicle_items(selected_installed) if row.get("item_type") not in SERIES]
        items.extend(job_options(doc)["technician"])

        return {

            "status": "success",

            "job_type": task_type,

            "direction": "Installed",

            "allowed_directions": ["Installed"],

            "vehicle_number": doc.vehicle_number,

            "groups": group_items(items),

        }

    allowed = DIRECTIONS.get(

        task_type,

        ("Installed", "Removed"),

    )

    if not direction:

        if len(allowed) == 1:

            direction = allowed[0]

        else:

            frappe.throw(

                _("direction is required. Allowed: {0}").format(

                    ", ".join(allowed)

                )

            )

    if direction not in allowed:

        frappe.throw(

            _("Invalid direction. Allowed: {0}").format(

                ", ".join(allowed)

            )

        )

    if direction == "Installed":

        items = get_warehouse_items(

            warehouse,

            selected_installed,

        )

    else:

        items = get_vehicle_items(selected_removed)

    response = {

        "status": "success",

        "job_type": task_type,

        "direction": direction,

        "allowed_directions": list(allowed),

        "groups": group_items(items),

    }

    if task_type == "Removal":

        response["destination_options"] = [

            "Customer",

            "Technician",

        ]

        response["move_to_options"] = [

            "Customer",

            "Technician",

        ]

    return response

def _set_images(job, rows):

    allowed = _fields('Job Image')

    existing = {r.name: r for r in job.get('job_images') or []}

    new_rows = []

    for row in rows:

        path = row.get('image') or row.get('image_url')

        if not path:

            frappe.throw(_('Each image must have an image path.'))

        if not isinstance(path, str) or not (path.startswith('/files/') or path.startswith('/private/files/')):

            frappe.throw(_('Image must be a Frappe file path under /files/ or /private/files/.'))

        file_doc = frappe.db.get_value('File', {'file_url': path}, ['name', 'attached_to_doctype', 'attached_to_name', 'is_private'], as_dict=True)

        if not file_doc:

            frappe.throw(_('File does not exist: {0}').format(path))

        if file_doc.attached_to_doctype and (file_doc.attached_to_doctype != 'Job' or file_doc.attached_to_name != job.name):

            frappe.throw(_('Image belongs to a different document: {0}').format(path))

        if file_doc.is_private and file_doc.attached_to_name != job.name:

            frappe.throw(_('Private image must be attached to this Job first.'))

        data = {'image': path}

        if 'comment' in allowed:

            data['comment'] = row.get('comment', '')

        new_rows.append(data)

    job.set('job_images', [])

    for data in new_rows:

        job.append('job_images', data)

def _payload(job):

    site = get_url().rstrip('/')
    vehicle_items = []

    if job.vehicle_number and frappe.db.exists("Vehicle", job.vehicle_number):
        vehicle = frappe.get_doc("Vehicle", job.vehicle_number)

        vehicle_items = [
            r.as_dict()
            for r in vehicle.get("custom_vehicle_item") or []
        ]

    item_installed_removed = [
        r.as_dict()
        for r in job.get("item_installed_removed") or []
    ]

    if job.task_type == "Swap":

        job_items = {
            (row.get("item"), row.get("serial_no") or None)
            for row in item_installed_removed
            if row.get("item")
        }

        remaining_vehicle_items = [
            {
                **row,
                "installed_or_removed": "Installed"
            }
            for row in vehicle_items
            if row.get("status") == "Installed"
            and (row.get("item"), row.get("serial_no") or None) not in job_items
        ]

        item_installed_removed = (
            remaining_vehicle_items + item_installed_removed
        )

    return {
        "name": job.name,
        "title": job.title,
        "status": job.status,
        "task": job.task,
        "task_type": job.task_type,
        "customer": job.customer,
        "vehicle_number": job.vehicle_number,
        "assigned_technician": job.assigned_technician,
        "technician_name": job.get("technician_name"),
        "date": job.date,
        "type": job.type,
        "make": job.make,
        "model": job.model,
        "color": job.color,
        "done_comment": job.get("done_comment"),
        "image_comment": (
            job.job_images[0].get("comment") or ""
            if job.get("job_images")
            else ""
        ),
        "hold_comment": job.get("hold_comment"),
        "completion_comment": job.get("completion_comment"),

        "item_installed_removed": item_installed_removed,

        'new_make': job.swap_make, 'new_model': job.swap_model,
        'new_color': job.swap_color, 'new_type': job.swap_type,

        "swap_items": [
            row.as_dict()
            for row in job.get("items") or []
        ],

        "job_images": [
            dict(
                name=r.name,
                idx=r.idx,
                image=r.image,
                image_url=site + r.image if r.image and r.image.startswith("/") else r.image,
                comment=r.get("comment") or ""
            )
            for r in job.get("job_images") or []
        ],

        "vehicle_items": vehicle_items,
    }

@frappe.whitelist(methods=["GET", "POST"])
def list_jobs(

    status: str | None = None,

    task: str | None = None,

    txt: str | None = None,

    page_length: int = 20,

    start: int = 0,

    filters: str | dict | list | None = None,

    sort_by: str = "creation",

    sort_order: str = "desc",

    search: str | None = None

):

    _admin()

    from fleet.apis.list_filter_utils import (

        parse_filters,

        get_order_by,

        get_pagination

    )

    status = _arg("status", status)

    task = _arg("task", task)

    txt = (_arg("txt", txt) or "").strip()

    search = _arg("search", search)
    if search is not None:
        txt = search.strip()

    filters = _arg("filters", filters)

    sort_by = _arg("sort_by", sort_by)

    sort_order = _arg("sort_order", sort_order)

    start, page_length = get_pagination(

        _arg("start", start),

        _arg("page_length", page_length)

    )

    parsed = json.loads(filters) if isinstance(filters, str) else filters
    conditions = apply_screen_filters("Job", parsed) if isinstance(parsed, dict) else parse_filters("Job", filters)

    if status and status.strip().lower() != "all":

        conditions.append(["status", "=", status])

    if task:

        conditions.append(["task", "=", task])

    order_by = get_order_by(

        "Job", sort_by, sort_order, default="creation"

    ).replace("`", "")

    statuses = [

        "Pending", "In Progress", "In Review",

        "On Hold", "Completed", "Cancelled"

    ]

    counts = {

        s: frappe.db.count("Job", {"status": s})

        for s in statuses

    }

    counts["All"] = frappe.db.count("Job")

    or_filters = []

    if txt:

        or_filters = [

            [field, "like", f"%{txt}%"]

            for field in (

                "name", "title", "customer",

                "vehicle_number", "technician_name"

            )

        ]

    rows = frappe.get_list(

        "Job",

        fields=[

            "name",

            "title",

            "status",

            "task",

            "task_type",

            "customer",

            "vehicle_number",

            "technician_name",

            "assigned_technician",

            "creation"

        ],

        filters=conditions,

        or_filters=or_filters,

        order_by=order_by,

        start=start,

        page_length=page_length + 1

    )

    has_more = len(rows) > page_length

    jobs = rows[:page_length]

    jobs_by_name = {job.name: job for job in jobs}
    for job in jobs:
        job["job_images"] = []

    if jobs:
        images = frappe.get_all(
            "Job Image",
            filters={
                "parent": ["in", list(jobs_by_name)],
                "parenttype": "Job",
                "parentfield": "job_images",
            },
            fields=["name", "parent", "idx", "image", "comment"],
            order_by="parent asc, idx asc",
        )
        site = get_url().rstrip('/')
        for image in images:
            jobs_by_name[image.parent]["job_images"].append({
                "name": image.name,
                "idx": image.idx,
                "image": image.image,
                "image_url": site + image.image if image.image and image.image.startswith("/") else image.image,
                "comment": image.comment or "",
            })

    return {

        "chip_counts": {

            "All": counts["All"],

            "Open": counts["Pending"],

            "Accepted": counts["In Review"],

            "In progress": counts["In Progress"],

            "Completed": counts["Completed"]

        },

        "status_counts": counts,

        "jobs": jobs,

        "start": start,

        "page_length": page_length,

        "has_more": has_more

    }

@frappe.whitelist(methods=['GET', 'POST'])
def job_details(name=None):

    _admin()

    name = _arg('name', name) or _arg('job')

    if not name:

        frappe.throw(_('Job name is required.'))

    return {'job': _payload(frappe.get_doc('Job', name))}

@frappe.whitelist(methods=['POST'])
def create_job(task=None, task_type=None, vehicle_number=None, assigned_technician=None, items=None, job_images=None, **kwargs):

    _admin()

    task = _arg('task', task)

    task_type = _arg('task_type', task_type)

    vehicle_number = _arg('vehicle_number', vehicle_number)

    assigned_technician = _arg('assigned_technician', assigned_technician)

    if not task or not task_type or not vehicle_number:

        frappe.throw(_('task, task_type and vehicle_number are required.'))

    if not frappe.db.exists('Task Type', task_type):

        frappe.throw(_('Invalid Task Type.'))

    task_doc = frappe.get_doc('Task', task)

    customer = task_doc.get('custom_customer')

    if not customer:

        frappe.throw(_('Task has no customer.'))

    vehicle_number = str(vehicle_number).replace(' ', '').upper()

    vehicle = _check_vehicle(vehicle_number, customer, task_type)

    if assigned_technician and not frappe.db.exists('Employee', assigned_technician):

        frappe.throw(_('Invalid assigned technician.'))

    values = {'doctype': 'Job', 'task': task, 'task_type': task_type, 'title': _arg('title') or f'{task_type} - {customer}', 'status': _arg('status') or 'Pending', 'customer': customer, 'vehicle_number': vehicle_number, 'assigned_technician': assigned_technician, 'technician_warehouse': _warehouse_for_technician(assigned_technician), 'customer_warehouse': _warehouse_for_customer(customer), 'date': _arg('date') or task_doc.get('custom_date') or today(), 'make': vehicle.make if vehicle else _arg('make'), 'model': vehicle.model if vehicle else _arg('model'), 'type': vehicle.custom_vehicle_type if vehicle else _arg('type'), 'color': vehicle.color if vehicle else _arg('color')}

    for field in ('is_chargeable', 'done_comment', 'hold_comment', 'completion_comment'):

        if _arg(field) is not None:

            values[field] = _arg(field)

    job = frappe.get_doc(values)

    if items is None:

        items = _arg('items', _arg('item_installed_removed'))

    if job_images is None:

        job_images = _arg('job_images')

    if items is not None:

        _set_items(job, expand_serial_rows(_rows(items, 'items')))

    if job_images is not None:

        _set_images(job, _rows(job_images, 'job_images'))

    job.insert(ignore_permissions=True)

    if 'custom_task_jobs' in _fields('Task'):

        task_doc.append('custom_task_jobs', {'task_type': task_type, 'vehicle': vehicle_number, 'status': job.status, 'job': job.name})

        task_doc.save(ignore_permissions=True)

    return {'message': 'Job created successfully', 'job': _payload(job)}

@frappe.whitelist(methods=["POST"])
def update_job(

    name=None,

    task=None,

    task_type=None,

    vehicle_number=None,

    new_vehicle_number=None,

    assigned_technician=None,

    title=None,

    status=None,

    date=None,

    make=None,

    model=None,

    type=None,

    color=None,

    done_comment=None,

    hold_comment=None,

    completion_comment=None,

    items=None,

    swap_items=None,

    new_type=None,

    new_make=None,

    new_model=None,

    new_color=None,

    images=None,

    new_images=None,

    image_comment=None,

    comment=None,

    **kwargs

):

    require_admin()

    from frappe.utils import now_datetime

    from frappe.utils.file_manager import save_file, delete_file

    name = (

        name

        or frappe.form_dict.get("name")

        or frappe.form_dict.get("job_name")

        or ""

    ).strip()

    if not name:

        frappe.throw(_("Job name is required."))

    if not frappe.db.exists("Job", name):

        frappe.throw(_("Job {0} not found.").format(name))

    from fleet.custom_py.completion_lock import assert_job_open

    assert_job_open(name)
    job_doc = frappe.get_doc("Job", name)

    if job_doc.status in ("Completed", "Cancelled"):

        frappe.throw(

            _("Completed or Cancelled Jobs cannot be updated.")

        )

    payload = {

        "task": task,

        "task_type": task_type,

        "vehicle_number": vehicle_number,

        "new_vehicle_number": new_vehicle_number,

        "assigned_technician": assigned_technician,

        "title": title,

        "status": status,

        "date": date,

        "make": make,

        "model": model,

        "type": type,

        "color": color,

        "swap_type": new_type,

        "swap_make": new_make,

        "swap_model": new_model,

        "swap_color": new_color,

        "done_comment": done_comment,

        "hold_comment": hold_comment,

        "completion_comment": completion_comment,

    }

    for fieldname, field_value in payload.items():

        if field_value is None:

            field_value = frappe.form_dict.get(fieldname)

        if field_value is not None:

            job_doc.set(fieldname, field_value)

    if items is None:

        items = frappe.form_dict.get("items")

    if swap_items is None:

        swap_items = frappe.form_dict.get("swap_items")

    def parse_rows(raw, label):

        if isinstance(raw, str):

            try:

                raw = frappe.parse_json(raw)

            except Exception:

                frappe.throw(_("Invalid JSON in {0}.").format(label))

        if not isinstance(raw, list):

            frappe.throw(_("{0} must be a JSON array.").format(label))

        if not all(isinstance(row, dict) for row in raw):

            frappe.throw(_("Every {0} row must be an object.").format(label))

        return raw

    if job_doc.task_type == "Swap":

        if swap_items is not None:

            swap_rows = parse_rows(swap_items, "swap_items")

            swap_table = job_doc.meta.get_field("items")

            regular_table = job_doc.meta.get_field("item_installed_removed")

            if not swap_table or swap_table.fieldtype != "Table":

                frappe.throw(_("Swap items child table is not configured."))

            if not regular_table or regular_table.fieldtype != "Table":

                frappe.throw(_("Job item child table is not configured."))

            swap_fields = {

                f.fieldname for f in frappe.get_meta(swap_table.options).fields

            }

            regular_fields = {

                f.fieldname for f in frappe.get_meta(regular_table.options).fields

            }

            old_vehicle = (job_doc.vehicle_number or "").replace(" ", "").upper()

            if not old_vehicle or not frappe.db.exists("Vehicle", old_vehicle):

                frappe.throw(_("Valid old vehicle number is required."))

            prepared_swap = []

            prepared_removed = []

            seen = set()

            for row in swap_rows:

                code = row.get("items")

                source = row.get("source") or "Old Vehicle"

                if not code:

                    frappe.throw(_("items is required in every swap_items row."))

                if source != "Old Vehicle":

                    frappe.throw(_("Only Old Vehicle source is supported for Swap Jobs."))

                key = (code, row.get("serial_no") or None)
                if key in seen:

                    frappe.throw(_("Duplicate swap item: {0}").format(code))

                seen.add(key)

                if not frappe.db.exists("Vehicle Item", {

                    "parent": old_vehicle, "item": code, "status": "Installed"

                }):

                    frappe.throw(_("Item {0} is not installed on old vehicle {1}.").format(

                        code, old_vehicle

                    ))

                details = frappe.db.get_value(

                    "Item", code,

                    ["item_name", "custom_item_type", "brand", "disabled"],

                    as_dict=True,

                )

                if not details or details.disabled:

                    frappe.throw(_("Item {0} is missing or disabled.").format(code))

                swap_data = {
                    "serial_no": key[1],
                    "items": code,

                    "source": "Old Vehicle",

                    "item_type": details.custom_item_type,

                    "item_name": details.item_name,

                    "brand": details.brand,

                }

                removed_data = {
                    "serial_no": key[1],
                    "item": code,

                    "item_type": details.custom_item_type,

                    "item_name": details.item_name,

                    "brand": details.brand,

                    "installed_or_removed": "Removed",

                }

                prepared_swap.append({k: v for k, v in swap_data.items() if k in swap_fields})

                prepared_removed.append({k: v for k, v in removed_data.items() if k in regular_fields})

            job_doc.set("items", [])

            job_doc.set("item_installed_removed", [])

            for row in prepared_swap:

                job_doc.append("items", row)

            for row in prepared_removed:

                job_doc.append("item_installed_removed", row)

    else:

        if swap_items is not None:

            frappe.throw(_("swap_items is supported only for Swap Jobs."))

        if items is not None:

            regular_rows = parse_rows(items, "items")

            allowed_fields = {

                "item", "item_type", "item_name", "brand", "serial_no",

                "installed_or_removed", "destination", "removal_reason",

                "replace_against", "replace_against_serial_no", "is_chargeable", "chargeable_reason",

                "chargeable_reason_description",

            }

            child_doctype = job_doc.meta.get_field("item_installed_removed").options

            valid_fields = {

                f.fieldname for f in frappe.get_meta(child_doctype).fields

            }

            job_doc.set("item_installed_removed", [])

            for row in regular_rows:

                job_doc.append("item_installed_removed", {

                    k: v for k, v in row.items()

                    if k in allowed_fields and k in valid_fields

                })

    images_provided = (

        "images" in frappe.form_dict

        or "images" in kwargs

        or images is not None

    )

    if images is None and "images" in frappe.form_dict:

        images = frappe.form_dict.get("images")

    if images is None and "images" in kwargs:

        images = kwargs.get("images")

    if new_images is None:

        new_images = frappe.form_dict.get("new_images", kwargs.get("new_images"))

    if image_comment is None:

        image_comment = frappe.form_dict.get("image_comment", kwargs.get("image_comment"))

    if image_comment is not None:

        image_comment = str(image_comment)

    uploaded_files = (

        frappe.request.files.getlist("new_images")

        if frappe.request else []

    )

    uploaded = []

    old_image_paths = []

    if images_provided:

        if isinstance(images, str):

            try:

                images = frappe.parse_json(images)

            except Exception:

                frappe.throw(_("Invalid JSON in images."))

        if images is None:

            images = []

        if not isinstance(images, list):

            frappe.throw(_("images must be a JSON array or null."))

        current_rows = {

            row.get("image"): row

            for row in job_doc.get("job_images") or []

            if row.get("image")

        }

        old_image_paths = list(current_rows)

        job_doc.set("job_images", [])

        for row in images:

            if not isinstance(row, dict):

                frappe.throw(_("Each image must be an object."))

            image_path = row.get("image")

            if not image_path:

                continue

            if image_path not in current_rows:

                frappe.throw(_("Image {0} does not belong to this Job.").format(image_path))

            job_doc.append("job_images", {

                "image": image_path,

                "comment": (image_comment if image_comment is not None else (row.get("comment", current_rows[image_path].get("comment")) or "")),

            })

    if new_images is not None:

        if isinstance(new_images, str):

            try:

                new_images = frappe.parse_json(new_images)

            except Exception:

                frappe.throw(_("Invalid JSON in new_images."))

        if new_images is None:

            new_images = []

        if not isinstance(new_images, list):

            frappe.throw(_("new_images must be a JSON array."))

        for row in new_images:

            if not isinstance(row, dict) or not row.get("image"):

                frappe.throw(_("Each new_images row must contain an image URL."))

            job_doc.append("job_images", {

                "image": row["image"],

                "comment": (image_comment if image_comment is not None else (row.get("comment") or "")),

            })

    upload_comment = image_comment if image_comment is not None else ""

    for idx, uploaded_file in enumerate(uploaded_files):

        image_bytes = uploaded_file.read()

        if not image_bytes:

            continue

        filename = uploaded_file.filename or (

            f"job_{job_doc.name}_{now_datetime().strftime('%Y%m%d_%H%M%S')}_{idx}.jpg"

        )

        if not (uploaded_file.mimetype and uploaded_file.mimetype.startswith("image/")):

            frappe.throw(_("Only image files are allowed: {0}").format(filename))

        file_doc = save_file(

            filename, image_bytes, "Job", job_doc.name, is_private=0

        )

        job_doc.append("job_images", {

            "image": file_doc.file_url,

            "comment": upload_comment,

        })

        uploaded.append(file_doc.file_url)

    if image_comment is not None:

        for image_row in job_doc.get("job_images") or []:

            image_row.comment = image_comment

    job_doc.save()

    if images_provided:

        new_image_paths = {

            row.get("image")

            for row in job_doc.get("job_images") or []

            if row.get("image")

        }

        for image_path in old_image_paths:

            if image_path in new_image_paths:

                continue

            file_records = frappe.get_all(

                "File",

                filters={

                    "attached_to_doctype": "Job",

                    "attached_to_name": job_doc.name,

                    "file_url": image_path,

                },

                pluck="name",

            )

            for file_name in file_records:

                other_file_exists = frappe.db.exists(

                    "File",

                    {

                        "file_url": image_path,

                        "name": ["!=", file_name],

                    }

                )

                if other_file_exists:

                    frappe.delete_doc(

                        "File",

                        file_name,

                        ignore_permissions=True,

                    )

                else:

                    delete_file(file_name)

    job_doc.reload()

    site_url = frappe.utils.get_url().rstrip("/")

    images_response = []

    for row in job_doc.get("job_images") or []:

        image_path = row.get("image") or ""

        images_response.append(

            {

                "name": row.name,

                "idx": row.idx,

                "image": image_path,

                "image_url": (

                    site_url + image_path

                    if image_path.startswith("/")

                    else image_path

                ),

                "comment": (image_comment if image_comment is not None else (row.get("comment") or "")),

            }

        )

    items_response = []

    for row in job_doc.get("item_installed_removed") or []:

        items_response.append(

            {

                "name": row.name,

                "idx": row.idx,

                "item": row.get("item"),

                "item_type": row.get("item_type"),

                "item_name": row.get("item_name"),

                "brand": row.get("brand"),

                "installed_or_removed": row.get(

                    "installed_or_removed"

                ),

                "destination": row.get("destination"),

                "removal_reason": row.get("removal_reason"),

                "replace_against": row.get("replace_against"),

                "is_chargeable": row.get("is_chargeable"),

                "chargeable_reason": row.get(

                    "chargeable_reason"

                ),

                "chargeable_reason_description": row.get(

                    "chargeable_reason_description"

                ),

            }

        )

    return {

        "message": "Job updated successfully",

        "job": {

            "name": job_doc.name,

            "title": job_doc.title,

            "status": job_doc.status,

            "task": job_doc.task,

            "task_type": job_doc.task_type,

            "customer": job_doc.customer,

            "vehicle_number": job_doc.vehicle_number,

            "new_vehicle_number": job_doc.get("new_vehicle_number"),

            "assigned_technician": job_doc.assigned_technician,

            "technician_name": job_doc.get(

                "technician_name"

            ),

            "date": job_doc.date,

            "type": job_doc.type,

            "make": job_doc.make,

            "model": job_doc.model,

            "color": job_doc.color,

            "new_type": job_doc.get("swap_type"),

            "new_make": job_doc.get("swap_make"),

            "new_model": job_doc.get("swap_model"),

            "new_color": job_doc.get("swap_color"),

            "swap_items": [

                {"name": row.name, "idx": row.idx, "source": row.get("source"),

                 "items": row.get("items"), "item_type": row.get("item_type"),

                 "item_name": row.get("item_name"), "brand": row.get("brand")}

                for row in job_doc.get("items") or []

            ],

            "done_comment": job_doc.get("done_comment"),

            "hold_comment": job_doc.get("hold_comment"),

            "completion_comment": job_doc.get(

                "completion_comment"

            ),

            "item_installed_removed": items_response,

            "job_images": images_response,

            "image_comment": image_comment,

        },

        "uploaded_images": uploaded,

    }

@frappe.whitelist(methods=["GET", "POST"])
def get_swap_item_options(job=None, source=None):

    """Available installed old-vehicle items or unlocked technician stock."""

    require_admin()

    job = job or frappe.form_dict.get("job")

    source = source or frappe.form_dict.get("source")

    if not job:

        frappe.throw(_("job is required."))

    if source not in ("Old Vehicle", "Technician"):

        frappe.throw(_("source must be Old Vehicle or Technician."))

    doc = frappe.get_doc("Job", job)

    if doc.task_type != "Swap":

        frappe.throw(_("This API supports Swap Jobs only."))

    if source == "Old Vehicle":

        if not doc.vehicle_number:

            frappe.throw(_("Old vehicle number is required on the Job."))

        vehicle = frappe.get_doc("Vehicle", doc.vehicle_number)

        if vehicle.custom_customer != doc.customer:

            frappe.throw(_("Old vehicle does not belong to Job customer."))

        units = list(dict.fromkeys(
            (row.item, row.get("serial_no") or None)
            for row in vehicle.get("custom_vehicle_item") or []
            if row.item and row.status == "Installed"
        ))
        codes = list({code for code, serial in units})

        details = {}

        if codes:

            details = {

                row.name: row

                for row in frappe.get_all(

                    "Item", filters={"name": ["in", codes], "disabled": 0},

                    fields=["name", "item_name", "custom_item_type", "brand"],

                )

            }

        result = [

            {"item": code, "items": code, "source": "Old Vehicle",
             **({"serial_no": serial} if serial else {}),

             "item_name": details[code].item_name,

             "item_type": details[code].custom_item_type,

             "brand": details[code].brand}

            for code, serial in units if code in details

        ]

        return {"status": "success", "job": doc.name, "source": source,

                "vehicle_number": vehicle.name, "total": len(result), "items": result}

    warehouse = (

        doc.get("technician_warehouse")

        or _warehouse_for_technician(doc.assigned_technician)

    )

    if not warehouse:

        frappe.throw(_("Technician warehouse is not configured."))

    rows = frappe.db.sql("""

        SELECT i.name AS item, i.item_name,

               i.custom_item_type AS item_type, i.brand,

               b.actual_qty AS qty

        FROM `tabBin` b

        INNER JOIN `tabItem` i ON i.name = b.item_code

        WHERE b.warehouse = %(warehouse)s

          AND b.actual_qty > 0

          AND i.disabled = 0

          AND COALESCE(i.custom_is_locked, 0) = 0

        ORDER BY i.custom_item_type, i.item_name

    """, {"warehouse": warehouse}, as_dict=True)

    from fleet.custom_py.accessory_units import warehouse_serials

    serials = warehouse_serials(warehouse, rows)
    result = [

        {"item": row.item, "items": row.item, "source": "Technician",
         **({"serial_nos": serials[row.item]} if row.item in serials else {}),

         "item_name": row.item_name, "item_type": row.item_type,

         "brand": row.brand, "qty": row.qty}

        for row in rows

    ]

    return {"status": "success", "job": doc.name, "source": source,

            "warehouse": warehouse, "total": len(result), "items": result}

@frappe.whitelist(methods=["POST"])
def upload_job_image(job, image_data=None, filename=None, comment=None):

    return task_v2.upload_job_image(job=job, image_data=image_data, filename=filename, comment=comment)
