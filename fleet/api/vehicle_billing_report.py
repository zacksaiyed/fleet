from fleet.api.error_handling import handle_api_errors

"""Bulk vehicle inventory and submitted subscription invoice export."""

from io import BytesIO

import frappe
from frappe import _
from frappe.utils import flt, getdate

from fleet.api.sim_activity import get_sim_classifications


VEHICLE_HEADERS = ["Customer ID", "Customer Name", "Vehicle", "Item", "Classification", "Installed On", "Last Activity Date"]
ACTIVITY_HEADERS = ["Customer ID", "Customer Name", "Vehicle", "SIM Item", "Last Activity Date", "Activity Detail ID", "Activity Import ID", "Classification", "Local Last Activity Date", "CB Last Activity Date"]
BILLING_HEADERS = ["Customer ID", "Customer Name", "Vehicle", "Subscription Item", "Billing Month", "Invoice", "Posting Date", "Currency", "Subscription Charge", "Payment Status (Invoice)", "Invoice Total", "Invoice Outstanding", "Classification"]


@frappe.whitelist(methods=["POST"])
@handle_api_errors
def get_report(from_date: str | None = None, to_date: str | None = None, customer: str | None = None) -> dict:
    vehicles, billing, activities = _collect_rows(from_date, to_date, customer)
    return {
        "vehicle_headers": VEHICLE_HEADERS, "billing_headers": BILLING_HEADERS,
        "vehicles": vehicles, "billing": billing,
        "vehicle_count": len(vehicles), "billing_count": len(billing),
        "activity_headers": ACTIVITY_HEADERS, "activities": activities, "activity_count": len(activities),
    }


@frappe.whitelist(methods=["GET"])
@handle_api_errors
def download_report(from_date: str | None = None, to_date: str | None = None, customer: str | None = None) -> None:
    from openpyxl import Workbook

    vehicles, billing, _activities = _collect_rows(from_date, to_date, customer)
    workbook = Workbook(write_only=True)
    for title, headers, rows in (
        ("Vehicles and SIM", VEHICLE_HEADERS, vehicles),
        ("Monthly Subscription", BILLING_HEADERS, billing),
    ):
        sheet = workbook.create_sheet(title)
        sheet.append(headers)
        for row in rows:
            if title == "Vehicles and SIM":
                row = [*row[:-1], None]
            sheet.append([_excel_value(value) for value in row])
    output = BytesIO()
    workbook.save(output)
    frappe.response.filename = "Vehicle-SIM-Subscription-Report.xlsx"
    frappe.response.filecontent = output.getvalue()
    frappe.response.type = "binary"


def _collect_rows(from_date=None, to_date=None, customer=None):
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
        "Vehicle Item", "parent", vehicle_names, ignore_permissions=True, filters={ "parenttype": "Vehicle", "parentfield": "custom_vehicle_item", "item_type": "SIM", "status": "Installed"},
        fields=["parent", "item", "date_of_installation", "date"], order_by="idx asc",
    )
    sim_by_vehicle = {}
    for row in sim_rows:
        sim_by_vehicle.setdefault(row.parent, []).append(row)
    activity_by_item = {}
    activity_by_class = {}
    activity_rows = _batch_rows(
        "Vehicle Activity Details", "vehicle", vehicle_names,
        filters={},
        fields=["name", "customer", "vehicle", "item", "last_activity_date", "vehicle_activity", "classification"],
        order_by="last_activity_date desc, name asc",
    )
    classes = get_sim_classifications([row.item for row in activity_rows + sim_rows if row.item])
    permitted_customers = {vehicle.name: vehicle.custom_customer for vehicle in vehicles}
    for row in activity_rows:
        if row.customer != permitted_customers.get(row.vehicle):
            continue
        if row.last_activity_date:
            activity_by_item.setdefault((row.vehicle, row.item), row.last_activity_date)
            classification = classes.get(row.item)
            if classification:
                activity_by_class.setdefault((row.vehicle, classification), row.last_activity_date)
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
        rows = sim_by_vehicle.get(vehicle.name)
        if not rows:
            inventory.append(prefix + [None, None, None, None])
        for row in rows or []:
            inventory.append(prefix + [row.item, classes.get(row.item, ""), row.date_of_installation or row.date, activity_by_item.get((vehicle.name, row.item))])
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
