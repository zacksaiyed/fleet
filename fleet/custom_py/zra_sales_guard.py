"""Keep legacy DigiTax hooks from blocking invoices without active sales settings."""

from copy import deepcopy
from functools import wraps
from importlib import import_module

import frappe

APP = "zambia_compliance_via_digitax"
HOOK_MODULE = f"{APP}.{APP}.overrides.sales_invoice"


def prepare_sales_submit(doc, method=None):
    if APP not in frappe.get_installed_apps():
        return
    # Change only the request-local hook list. The dispatcher checks every invoice
    # independently, including multiple companies submitted by the same worker.
    hooks = deepcopy(frappe.get_doc_hooks())
    events = hooks.get("Sales Invoice", {})
    events["on_submit"] = [
        "fleet.custom_py.zra_sales_guard.on_sales_submit"
        if handler == f"{HOOK_MODULE}.on_submit" else handler
        for handler in events.get("on_submit", [])
    ]
    frappe.local.doc_events_hooks = hooks


def on_sales_submit(doc, method=None):
    return _guard_submit(_digitax_submit)(doc, method)


def _digitax_submit(doc, method=None):
    # Disabled integrations must not import legacy code or its dependencies.
    return import_module(HOOK_MODULE).on_submit(doc, method)


def _guard_submit(handler):
    @wraps(handler)
    def submit(doc, method=None):
        if doc.get("custom_prevent_sis_submission") or doc.get("is_opening") == "Yes":
            return
        if not frappe.db.exists("DocType", "ZRA SIS Settings"):
            return
        if not doc.get("company") or not frappe.db.exists("ZRA SIS Settings", {
            "company_name": doc.company,
            "is_active": 1,
            "sales_auto_submission_enabled": 1,
        }):
            return
        return handler(doc, method)

    submit.fleet_settings_guard = True
    return submit
