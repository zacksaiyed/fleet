"""Correct confirmed ZMW amounts that were incorrectly labelled as ZAR.

This is a label correction for two named companies, not an FX conversion.
All numeric amounts and exchange rates remain unchanged.
"""

import frappe

COMPANIES = ("Track and Trace Zambia Limited", "Track and Trace Zambia Limited (Black)")


def execute():
    changes = preview()
    for change in changes:
        frappe.db.set_value(change["doctype"], {"name": ["in", change["names"]]},
                            change["field"], "ZMW", update_modified=False)
    frappe.db.set_value("Currency", "ZMW", "enabled", 1, update_modified=False)
    if frappe.db.get_single_value("Global Defaults", "default_company") in COMPANIES:
        if frappe.db.get_single_value("Global Defaults", "default_currency") == "ZAR":
            frappe.db.set_single_value("Global Defaults", "default_currency", "ZMW")
    frappe.clear_cache()


def preview() -> list[dict]:
    """Return scoped currency-label changes without writing to the database."""
    changes = []
    for company in COMPANIES:
        currency = frappe.db.get_value("Company", company, "default_currency")
        if currency and currency not in ("ZAR", "ZMW"):
            frappe.throw(f"Currency correction expects ZAR or ZMW for {company}, found {currency}.")
    for doctype, company_field in _company_doctypes():
        meta = frappe.get_meta(doctype)
        if meta.issingle or meta.is_virtual:
            continue
        names = frappe.get_all(doctype, filters={company_field: ["in", COMPANIES]}, pluck="name")
        if names:
            _collect_changes(meta, names, changes)
    return changes


def _company_doctypes() -> list[tuple[str, str]]:
    fields = frappe.get_all("DocField", filters={"fieldname": "company", "fieldtype": "Link", "options": "Company"},
                            fields=["parent"])
    custom = frappe.get_all("Custom Field", filters={"fieldname": "company", "fieldtype": "Link", "options": "Company"},
                            fields=["dt"])
    return [("Company", "name"), *((name, "company") for name in sorted(
        {row.parent for row in fields} | {row.dt for row in custom}))]


def _collect_changes(meta, names: list[str], changes: list[dict]) -> None:
    for field in meta.fields:
        if field.fieldtype == "Link" and field.options == "Currency":
            for offset in range(0, len(names), 500):
                matching = frappe.get_all(meta.name, filters={
                    "name": ["in", names[offset:offset + 500]], field.fieldname: "ZAR",
                }, pluck="name")
                if matching:
                    changes.append({"doctype": meta.name, "field": field.fieldname, "names": matching})
        elif field.fieldtype in ("Table", "Table MultiSelect") and field.options:
            child = frappe.get_meta(field.options)
            children = frappe.get_all(child.name, filters={
                "parenttype": meta.name, "parentfield": field.fieldname, "parent": ["in", names],
            }, pluck="name")
            if children:
                _collect_changes(child, children, changes)
