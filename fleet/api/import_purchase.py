"""Create a draft service purchase invoice from an Item import."""

from math import isfinite

import frappe
from frappe import _
from frappe.utils import getdate, today

from erpnext.accounts.party import get_party_account
from erpnext.setup.doctype.item_group.item_group import get_item_group_defaults


@frappe.whitelist(methods=["POST"])
def get_purchase_context(data_import: str, company: str = "", supplier: str = "") -> dict:
    source = _get_source(data_import)
    source.check_permission("write")
    frappe.has_permission("Purchase Invoice", "create", throw=True)
    item, quantity = _get_import_items(source)
    company = company or frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default("company")
    defaults = _get_accounting_defaults(item, company, supplier) if company else {}
    return {
        "item_code": item.name, "item_name": item.item_name, "item_group": source.custom_item_type,
        "qty": quantity, "company": company, "posting_date": today(),
        "purchase_invoice": _existing_invoice(source),
        "naming_series": frappe.get_meta("Purchase Invoice").get_field("naming_series").options,
        **defaults,
    }


@frappe.whitelist(methods=["POST"])
def prepare_purchase_entry(
    data_import: str, company: str, supplier: str, posting_date: str, rate: float, expected_qty: float,
    bill_no: str = "", bill_date: str = "", due_date: str = "", naming_series: str = "",
) -> dict:
    source = _get_source(data_import)
    source.check_permission("write")
    frappe.has_permission("Purchase Invoice", "create", throw=True)
    existing = _existing_invoice(source)
    if existing:
        return {"name": existing, "existing": True}
    frappe.get_doc("Company", company).check_permission("read")
    frappe.get_doc("Supplier", supplier).check_permission("read")
    if not isfinite(rate) or rate < 0:
        frappe.throw(_("Unit Price must be a finite number greater than or equal to zero."))
    item, quantity = _get_import_items(source)
    if quantity != expected_qty:
        frappe.throw(_("The import quantity has changed. Close and reopen the purchase popup."))
    return {
        "defaults": {
            "company": company, "supplier": supplier, "posting_date": getdate(posting_date),
            "bill_no": bill_no, "bill_date": getdate(bill_date) if bill_date else None,
            "due_date": getdate(due_date) if due_date else None,
            "naming_series": naming_series or frappe.get_meta("Purchase Invoice").get_field("naming_series").options.split("\n")[0],
            "currency": frappe.get_cached_value("Company", company, "default_currency"),
            "conversion_rate": 1, "ignore_pricing_rule": 1, "update_stock": 0,
            "remarks": _("Created from Item import {0}.").format(source.name),
        },
        "item": {"item_code": item.name, "item_name": item.item_name, "qty": quantity,
                 "rate": rate, "uom": item.stock_uom, "stock_uom": item.stock_uom,
                 "conversion_factor": 1, "stock_qty": quantity, "amount": quantity * rate},
    }


@frappe.whitelist(methods=["POST"])
def create_purchase_entry(
    data_import: str, company: str, supplier: str, posting_date: str,
    rate: float, credit_to: str, expense_account: str, cost_center: str, expected_qty: float,
    bill_no: str = "", bill_date: str = "", due_date: str = "", naming_series: str = "",
) -> dict:
    source = _get_source(data_import)
    source.check_permission("write")
    frappe.has_permission("Purchase Invoice", "create", throw=True)
    frappe.db.sql("SELECT name FROM `tabData Import` WHERE name = %s FOR UPDATE", (source.name,))
    source = _get_source(data_import)
    existing = _existing_invoice(source)
    if existing:
        return {"name": existing, "existing": True}
    if not isfinite(rate) or rate < 0:
        frappe.throw(_("Unit Price must be a finite number greater than or equal to zero."))
    item, quantity = _get_import_items(source)
    if quantity != expected_qty:
        frappe.throw(_("The import quantity has changed. Close and reopen the purchase popup."))
    defaults = _get_accounting_defaults(item, company, supplier)
    _check_account(credit_to, company, account_type="Payable")
    _check_account(expense_account, company, root_type="Expense")
    center = frappe.get_doc("Cost Center", cost_center)
    center.check_permission("read")
    if center.company != company or center.is_group or center.get("disabled"):
        frappe.throw(_("Select an active cost center in the selected company."))
    invoice = frappe.get_doc({
        "doctype": "Purchase Invoice", "company": company, "supplier": supplier,
        "posting_date": getdate(posting_date), "bill_no": bill_no,
        "bill_date": getdate(bill_date) if bill_date else None,
        "due_date": getdate(due_date) if due_date else None,
        "currency": defaults["currency"], "conversion_rate": 1,
        "credit_to": credit_to, "cost_center": cost_center,
        "update_stock": 0, "ignore_pricing_rule": 1,
        "remarks": _("Created from Item import {0}.").format(source.name),
        "items": [{"item_code": item.name, "qty": quantity, "rate": rate,
                   "expense_account": expense_account, "cost_center": cost_center}],
    })
    if naming_series:
        invoice.naming_series = naming_series
    invoice.set_missing_values()
    invoice.insert()
    source.db_set("custom_purchase_invoice", invoice.name)
    return {"name": invoice.name, "qty": quantity, "rate": rate, "amount": invoice.items[0].amount}


def _get_source(name):
    source = frappe.get_doc("Data Import", name)
    source.check_permission("read")
    if source.reference_doctype != "Item" or source.import_type != "Insert New Records":
        frappe.throw(_("Purchase entries are available only for new Item imports."))
    if not source.custom_item_type:
        frappe.throw(_("Select an Item Type before adding a purchase entry."))
    if not source.import_file:
        frappe.throw(_("Upload a CSV or Excel file before adding a purchase entry."))
    frappe.get_doc("File", {"file_url": source.import_file}).check_permission("read")
    return source


def _get_import_items(source):
    payloads = source.get_importer().import_file.get_payloads_for_import()
    if not payloads:
        frappe.throw(_("The import file has no Item records."))
    for payload in payloads:
        group = payload.doc.get("custom_item_type") or source.custom_item_type or payload.doc.get("item_group")
        if group != source.custom_item_type:
            frappe.throw(_("The file contains multiple Item Types. Use one Item Type per purchase entry."))
    return _get_service_item(source.custom_item_type), len(payloads)


def _get_service_item(item_group):
    group = frappe.get_doc("Item Group", item_group)
    group.check_permission("read")
    # Serialize automatic creation for imports of the same Item Group.
    frappe.db.get_value("Item Group", item_group, "name", for_update=True)
    filters = {
        "item_group": item_group, "custom_item_type": "Services", "is_stock_item": 0,
        "is_purchase_item": 1, "has_variants": 0, "disabled": 0,
    }
    preferred = f"{item_group} Service"
    names = frappe.get_list("Item", filters={**filters, "name": preferred}, pluck="name")
    if names:
        name = preferred
    else:
        names = frappe.get_list("Item", filters=filters, pluck="name", order_by="name", limit_page_length=2)
        if not names and not frappe.db.exists("Item", preferred):
            return frappe.get_doc({
                "doctype": "Item", "item_code": preferred, "item_name": preferred,
                "item_group": item_group, "custom_item_type": "Services", "stock_uom": "Nos",
                "is_stock_item": 0, "is_purchase_item": 1, "is_sales_item": 0,
                "include_item_in_manufacturing": 0,
            }).insert()
        if len(names) != 1:
            frappe.throw(_("Configure one active purchase-enabled service Item for Item Group {0}.").format(item_group))
        name = names[0]
    item = frappe.get_doc("Item", name)
    item.check_permission("read")
    return item


def _get_accounting_defaults(item, company, supplier=""):
    company_doc = frappe.get_doc("Company", company)
    company_doc.check_permission("read")
    if supplier:
        frappe.get_doc("Supplier", supplier).check_permission("read")
    group_defaults = get_item_group_defaults(item.name, company)
    item_defaults = next((row for row in item.item_defaults if row.company == company), frappe._dict())
    return {
        "currency": company_doc.default_currency,
        "expense_account": item_defaults.get("expense_account") or group_defaults.get("expense_account") or company_doc.default_expense_account,
        "cost_center": item_defaults.get("buying_cost_center") or group_defaults.get("buying_cost_center") or company_doc.cost_center,
        "credit_to": get_party_account("Supplier", supplier or None, company),
    }


def _check_account(name, company, **expected):
    account = frappe.get_doc("Account", name)
    account.check_permission("read")
    if account.company != company or account.is_group or account.disabled or any(
        account.get(field) != value for field, value in expected.items()
    ):
        frappe.throw(_("Account {0} is not valid for this company and purpose.").format(name))


def _existing_invoice(source):
    name = source.get("custom_purchase_invoice")
    if name and frappe.db.exists("Purchase Invoice", name):
        invoice = frappe.get_doc("Purchase Invoice", name)
        if invoice.docstatus != 2:
            invoice.check_permission("read")
            return name
    return None
