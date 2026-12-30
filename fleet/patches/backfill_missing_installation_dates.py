"""Fill undated installed items from their existing date or row creation date."""

import frappe
from frappe.query_builder.functions import Coalesce, CustomFunction


def execute():
    row = frappe.qb.DocType("Vehicle Item")
    date = CustomFunction("DATE", ["value"])
    installed = (row.parenttype == "Vehicle") & (row.status == "Installed")
    (
        frappe.qb.update(row)
        .set(row.date_of_installation, Coalesce(row.date, date(row.creation)))
        .where(installed & row.date_of_installation.isnull())
    ).run()
    (
        frappe.qb.update(row)
        .set(row.date, row.date_of_installation)
        .where(installed & row.date.isnull() & row.date_of_installation.notnull())
    ).run()
