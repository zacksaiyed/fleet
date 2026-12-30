"""Bulk vehicle inventory and submitted subscription invoice export."""

from io import BytesIO

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

from fleet.api.error_handling import handle_api_errors
from fleet.custom_py.vehicle_export_classification import active_iot_groups

VEHICLE_HEADERS = ["Customer ID", "Customer Name", "Vehicle", "Item Code", "Classification", "Installed On", "Last Activity Date", "Item Type"]
ACTIVITY_HEADERS = ["Customer ID", "Customer Name", "Vehicle", "SIM Item", "Last Activity Date", "Activity Detail ID", "Activity Import ID", "Classification", "Local Last Activity Date", "CB Last Activity Date"]
ERROR_HEADERS = VEHICLE_HEADERS + ["Missing Details"]
BILLING_HEADERS = ["Customer ID", "Customer Name", "Vehicle", "Subscription Item", "Billing Month", "Invoice", "Posting Date", "Currency", "Subscription Charge", "Payment Status (Invoice)", "Invoice Total", "Invoice Outstanding", "Classification"]


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def get_report(from_date: str | None = None, to_date: str | None = None, customer: str | None = None) -> dict:
    vehicles, billing, activities = _collect_rows(from_date, to_date, customer)
    _valid, errors = _split_vehicle_rows(vehicles)
    return {
        "error_headers": ERROR_HEADERS, "errors": errors, "error_count": len(errors),
        "vehicle_headers": VEHICLE_HEADERS, "billing_headers": BILLING_HEADERS,
        "vehicles": vehicles, "billing": billing,
        "vehicle_count": len(vehicles), "billing_count": len(billing),
        "activity_headers": ACTIVITY_HEADERS, "activities": activities, "activity_count": len(activities),
    }


@frappe.whitelist(methods=["GET"])
@handle_api_errors
def download_report(from_date: str | None = None, to_date: str | None = None, customer: str | None = None) -> None:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.utils import get_column_letter

    vehicles, billing, _activities = _collect_rows(from_date, to_date, customer, include_activities=False)
    vehicles, errors = _split_vehicle_rows(vehicles)
    workbook = Workbook(write_only=True)
    for title, headers, rows in (
        ("Vehicles and GPS", VEHICLE_HEADERS, vehicles),
        ("Monthly Subscription", BILLING_HEADERS, billing),
        ("Errors", ERROR_HEADERS, errors),
    ):
        if title in ("Vehicles and GPS", "Errors"):
            headers = headers[:4] + [headers[7]] + headers[4:7] + headers[8:]
        sheet = workbook.create_sheet(title)
        sheet.freeze_panes = "A2"
        for index, header in enumerate(headers, 1):
            width = 52 if header == "Missing Details" else (32 if header == "Customer Name" else 23)
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.append(headers)
        for row in rows:
            if title in ("Vehicles and GPS", "Errors"):
                # This column is an input for the next activity import.
                row = list(row)
                row[6] = None
                row = row[:4] + [row[7]] + row[4:7] + row[8:]
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, value=_excel_value(value))
                if hasattr(value, "strftime"):
                    cell.number_format = "yyyy-mm-dd"
                cells.append(cell)
            sheet.append(cells)
    output = BytesIO()
    workbook.save(output)
    frappe.response.filename = "Vehicle-GPS-Subscription-Report.xlsx"
    frappe.response.filecontent = output.getvalue()
    frappe.response.type = "binary"


def _split_vehicle_rows(rows):
    valid, errors = [], []
    for row in rows:
        missing = [label for index, label in ((3, "Installed GPS item"), (5, "GPS installation date"))
                   if not row[index]]
        if missing:
            errors.append([*row, "; ".join(missing)])
        else:
            valid.append(row)
    return valid, errors


def _collect_rows(from_date=None, to_date=None, customer=None, include_activities=True):
    invoice_filters = {"docstatus": 1}
    if from_date and to_date:
        start, end = getdate(from_date), getdate(to_date)
        if start > end:
            frappe.throw(_("From Date must not be after To Date."))
        invoice_filters["posting_date"] = ["between", [start, end]]
    elif from_date or to_date:
        frappe.throw(_("Provide both dates or leave both empty for all data."))
    for doctype in ("Customer", "Vehicle", "Sales Invoice", "Vehicle Activity Details"):
        frappe.has_permission(doctype, "read", throw=True)
    if customer:
        frappe.get_doc("Customer", customer).check_permission("read")
    customers = frappe.get_list("Customer", filters={"name": customer} if customer else {},
                                fields=["name", "customer_name"], limit_page_length=0)
    customer_names = {row.name: row.customer_name for row in customers}
    if not customer_names:
        return [], [], []
    vehicles = _batch_rows(
        "Vehicle", "custom_customer", list(customer_names), filters={},
        fields=["name", "custom_customer"], order_by="custom_customer asc, name asc",
    )
    vehicle_names = [row.name for row in vehicles]
    if not vehicle_names:
        return [], [], []
    sim_rows = _batch_rows(
        "Vehicle Item", "parent", vehicle_names, ignore_permissions=True, filters={ "parenttype": "Vehicle", "parentfield": "custom_vehicle_item", "item_type": "SIM"},
        fields=["parent", "item", "status", "date_of_installation", "date_of_removal", "date"], order_by="idx asc",
    )
    sim_by_vehicle = {}
    for row in sim_rows:
        if row.status == "Installed":
            sim_by_vehicle.setdefault(row.parent, []).append(row)
    gps_rows = _batch_rows(
        "Vehicle Item", "parent", vehicle_names, ignore_permissions=True,
        filters={"parenttype": "Vehicle", "parentfield": "custom_vehicle_item",
                 "item_type": ["in", frappe.get_all("Item Group", filters={"custom_is_subscription": 1, "is_group": 0}, pluck="name")], "status": "Installed"},
        fields=["parent", "item", "item_type", "date_of_installation", "date"], order_by="idx asc",
    )
    gps_by_vehicle = {}
    for row in gps_rows:
        gps_by_vehicle.setdefault(row.parent, []).append(row)
    activity_by_class = {}
    activity_rows = _batch_rows(
        "Vehicle Activity Details", "vehicle", vehicle_names,
        filters={},
        fields=["name", "customer", "vehicle", "item", "last_activity_date", "vehicle_activity", "classification"],
        order_by="last_activity_date desc, name asc",
    ) if include_activities else []
    codes = sorted({row.item for row in activity_rows + sim_rows + gps_rows if row.item})
    item_rows = _batch_rows(
        "Item", "name", codes, ignore_permissions=True, filters={},
        fields=["name", "item_group", "custom_item_type", "custom_sim_type", "custom_linked_device"],
    )
    item_map = {row.name: row for row in item_rows}
    classes = {row.name: {"LOCAL": "Local", "IOT": "CB", "CB": "CB"}.get(
        (row.custom_sim_type or "").upper(), "") for row in item_rows if row.custom_item_type == "SIM"}
    iot_groups = active_iot_groups(sim_rows, item_map, to_date or today())
    permitted_customers = {vehicle.name: vehicle.custom_customer for vehicle in vehicles}
    for row in activity_rows:
        if row.customer != permitted_customers.get(row.vehicle):
            continue
        if row.last_activity_date:
            classification = classes.get(row.item)
            if classification:
                activity_by_class.setdefault((row.vehicle, classification), row.last_activity_date)
    latest_by_vehicle = {}
    for (vehicle_name, _kind), activity_date in activity_by_class.items():
        previous = latest_by_vehicle.get(vehicle_name)
        if not previous or getdate(activity_date) > getdate(previous):
            latest_by_vehicle[vehicle_name] = activity_date
    activities = []
    for row in activity_rows:
        if row.customer != permitted_customers.get(row.vehicle):
            continue
        activities.append([row.customer, customer_names[row.customer], row.vehicle, row.item,
                           row.last_activity_date, row.name, row.vehicle_activity, classes.get(row.item, ""),
                           activity_by_class.get((row.vehicle, "Local")), activity_by_class.get((row.vehicle, "CB"))])
    inventory = []
    for vehicle in vehicles:
        prefix = [vehicle.custom_customer, customer_names[vehicle.custom_customer], vehicle.name]
        rows = gps_by_vehicle.get(vehicle.name)
        sim_classes = {classes.get(row.item) for row in sim_by_vehicle.get(vehicle.name, [])}
        classification = " / ".join(kind for kind in ("Local", "CB") if kind in sim_classes)
        last_activity = latest_by_vehicle.get(vehicle.name)
        if not rows:
            inventory.append(prefix + [None, classification or None, None, last_activity, None])
        for row in rows or []:
            item = item_map.get(row.item)
            group = ((item.item_group or item.custom_item_type) if item else row.item_type) or ""
            kind = "CB" if group.casefold() in iot_groups.get(vehicle.name, set()) else "LOCAL"
            inventory.append(prefix + [row.item, "CB" if kind == "CB" else "Local",
                                       row.date_of_installation or row.date, None, row.item_type])
    invoices = _batch_rows(
        "Sales Invoice", "customer", list(customer_names), filters=invoice_filters,
        fields=["name", "customer", "posting_date", "currency", "grand_total", "outstanding_amount", "is_return"],
        order_by="posting_date asc, name asc",
    )
    invoice_map = {row.name: row for row in invoices}
    if not invoice_map:
        return inventory, [], activities
    items = _batch_rows(
        "Sales Invoice Item", "parent", list(invoice_map), ignore_permissions=True, filters={ "parenttype": "Sales Invoice", "parentfield": "items", "custom_is_subscription": 1},
        fields=["parent", "custom_vehicle", "item_code", "custom_billing_month_label", "amount", "custom_vehicle_type"], order_by="parent asc, idx asc",
    )
    billing = []
    permitted_vehicles = set(vehicle_names)
    for item in items:
        if item.custom_vehicle not in permitted_vehicles:
            continue
        invoice = invoice_map[item.parent]
        billing.append([
            invoice.customer, customer_names[invoice.customer], item.custom_vehicle, item.item_code,
            item.custom_billing_month_label, invoice.name, invoice.posting_date, invoice.currency,
            item.amount, _payment_status(invoice), invoice.grand_total, invoice.outstanding_amount,
            {"CB": "CB", "LOCAL": "Local"}.get((item.custom_vehicle_type or "").upper(), ""),
        ])
    billing.sort(key=lambda row: (str(row[4] or ""), str(row[0]), str(row[2]), str(row[5])))
    return inventory, billing, activities


def _payment_status(invoice):
    if invoice.is_return:
        return "Credit Note"
    outstanding, total = flt(invoice.outstanding_amount), flt(invoice.grand_total)
    if outstanding <= 0:
        return "Paid"
    return "Partly Paid" if outstanding < total else "Unpaid"


def _excel_value(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    return value


def _batch_rows(doctype, fieldname, names, filters, fields, ignore_permissions=False, order_by=None):
    rows = []
    for offset in range(0, len(names), 100):
        batch_filters = dict(filters)
        batch_filters[fieldname] = ["in", names[offset:offset + 100]]
        query = frappe.get_all if ignore_permissions else frappe.get_list
        rows.extend(query(doctype, filters=batch_filters, fields=fields, order_by=order_by, limit_page_length=0))
    return rows
