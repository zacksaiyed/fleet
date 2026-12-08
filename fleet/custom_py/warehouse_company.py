import frappe
from frappe import _


def global_stock_company() -> str:
    company = frappe.db.get_single_value("Global Defaults", "default_company")
    if not company:
        frappe.throw(_("Set Default Company in Global Defaults before selecting Fleet warehouses."))
    return company


def validate_stock_warehouse(warehouse: str) -> None:
    if warehouse and frappe.db.get_value("Warehouse", warehouse, "company") != global_stock_company():
        frappe.throw(_("Warehouse {0} must belong to the Global Default Company {1}.").format(warehouse, global_stock_company()))
