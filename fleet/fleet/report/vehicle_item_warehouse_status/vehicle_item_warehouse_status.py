import frappe


def execute(filters=None):
    return get_columns(), get_data(filters)


def get_columns():
    return [
        {"label": "Sr.",                "fieldname": "sr_no",              "fieldtype": "Int",                             "width": 60},
        {"label": "Vehicle",            "fieldname": "vehicle",            "fieldtype": "Link",    "options": "Vehicle",   "width": 150},
        {"label": "Customer",           "fieldname": "customer",           "fieldtype": "Link",    "options": "Customer",  "width": 180},
        {"label": "Item",               "fieldname": "item",               "fieldtype": "Data",    "align": "left",        "width": 160},
        {"label": frappe._("Accessory Serial No"), "fieldname": "serial_no", "fieldtype": "Link", "options": "Serial No", "width": 155},
        {"label": frappe._("Installation Job"), "fieldname": "installation_job", "fieldtype": "Link", "options": "Job", "width": 155},
        {"label": frappe._("Stock Entry"), "fieldname": "stock_entry", "fieldtype": "Link", "options": "Stock Entry", "width": 155},
        {"label": frappe._("Installation Invoice"), "fieldname": "invoice", "fieldtype": "Link", "options": "Sales Invoice", "width": 155},
        {"label": "Item Type",          "fieldname": "item_type",          "fieldtype": "Link",    "options": "Item Group", "width": 130},
        {"label": "Customer Warehouse", "fieldname": "customer_warehouse", "fieldtype": "Link",    "options": "Warehouse", "width": 220},
        {"label": "Current Warehouse",  "fieldname": "current_warehouse",  "fieldtype": "Link",    "options": "Warehouse", "width": 220},
        {"label": "Status",             "fieldname": "status",             "fieldtype": "Data",                            "width": 130},
    ]


def get_data(filters):
    rows = frappe.db.sql("""
        SELECT
            v.name              AS vehicle,
            v.custom_customer   AS customer,
            vi.item,
            vi.item_type, vi.serial_no, vi.installation_job,
            i.custom_current_warehouse  AS current_warehouse,
            w.name              AS customer_warehouse
        FROM `tabVehicle` v
        JOIN `tabVehicle Item` vi
            ON vi.parent = v.name AND vi.status = 'Installed'
        LEFT JOIN `tabItem` i
            ON i.name = vi.item
        LEFT JOIN `tabWarehouse` w
            ON w.custom_customer_name = v.custom_customer AND w.disabled = 0
            AND (COALESCE(vi.serial_no, '') = '' OR w.company = %(company)s)
        WHERE v.custom_customer IS NOT NULL
          AND v.custom_customer != ''
          AND vi.item IS NOT NULL
          AND vi.item != ''
        ORDER BY v.name, vi.item
    """, {"company": frappe.db.get_single_value("Global Defaults", "default_company")}, as_dict=True)

    # Fetch all existing item codes in one query for efficiency
    all_items = {
        r.name
        for r in frappe.get_all("Item", fields=["name"], limit=0)
    }

    rows = _resolve_accessories(rows)
    result = []
    for idx, row in enumerate(rows, 1):
        row.sr_no = idx
        if row.item not in all_items:
            row.status = "Item Not Found"
        elif row.current_warehouse and row.customer_warehouse and row.current_warehouse == row.customer_warehouse:
            row.status = "Correct"
        else:
            row.status = "Mismatch"
        result.append(row)

    return result


def _visible(doctype, names):
    if not names or not frappe.has_permission(doctype, "read"):
        return set()
    return set(frappe.get_list(doctype, filters={"name": ["in", sorted(names)]}, pluck="name", limit_page_length=0))


def _resolve_accessories(rows):
    units = [r for r in rows if r.serial_no]
    if not units:
        return rows
    vehicles = _visible("Vehicle", {r.vehicle for r in units})
    jobs = _visible("Job", {r.installation_job for r in units if r.installation_job})
    company = frappe.db.get_single_value("Global Defaults", "default_company")
    stock = {}
    if frappe.has_permission("Serial No", "read"):
        stock = dict(frappe.get_list("Serial No", filters={
            "name": ["in", list({r.serial_no for r in units})], "company": company,
        }, fields=["name", "warehouse"], as_list=True, limit_page_length=0))
    locations = _visible("Warehouse", {w for w in stock.values() if w})
    entries, invoices = {}, {}
    if jobs:
        entries = {(job, serial): voucher for job, serial, voucher in frappe.db.sql("""
            SELECT se.custom_job, sbe.serial_no, se.name
            FROM `tabStock Entry` se
            JOIN `tabSerial and Batch Bundle` b ON b.voucher_type='Stock Entry' AND b.voucher_no=se.name
            JOIN `tabSerial and Batch Entry` sbe ON sbe.parent=b.name
            WHERE se.custom_job IN %s AND se.company=%s AND se.docstatus=1 AND b.docstatus=1
        """, (tuple(jobs), company))}
        invoices = {(job, serial): invoice for job, serial, invoice in frappe.db.sql("""
            SELECT i.custom_source_job, i.custom_accessory_serial_no, i.parent
            FROM `tabSales Invoice Item` i JOIN `tabSales Invoice` s ON s.name=i.parent
            WHERE i.custom_source_job IN %s AND s.docstatus=1 AND s.is_return=0
        """, (tuple(jobs),))}
    allowed_entries = _visible("Stock Entry", set(entries.values()))
    allowed_invoices = _visible("Sales Invoice", set(invoices.values()))
    for row in units:
        row.current_warehouse = stock.get(row.serial_no)
        if row.installation_job not in jobs:
            row.installation_job = None
        key = (row.installation_job, row.serial_no)
        if entries.get(key) in allowed_entries:
            row.stock_entry = entries[key]
        if invoices.get(key) in allowed_invoices:
            row.invoice = invoices[key]
    return [r for r in rows if not r.serial_no or (
        r.serial_no in stock and r.vehicle in vehicles
        and (not r.current_warehouse or r.current_warehouse in locations)
    )]
