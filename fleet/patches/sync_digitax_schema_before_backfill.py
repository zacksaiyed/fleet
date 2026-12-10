"""DigiTax's post-model data patch needs its exported custom columns first."""

import frappe
from frappe import _
from frappe.modules.utils import sync_customizations


def execute():
    app = "zambia_compliance_via_digitax"
    if app not in frappe.get_installed_apps():
        return
    # Fleet precedes DigiTax in this site's patch order. Normal customization
    # sync happens later than post_model_sync data patches.
    sync_customizations(app=app)
    frappe.clear_cache(doctype="Sales Invoice")
    if not frappe.db.has_column("Sales Invoice", "custom_sis_ledger_entry"):
        frappe.throw(
            _("DigiTax customizations did not create Sales Invoice.custom_sis_ledger_entry. "
              "Check the installed DigiTax version and its exported Sales Invoice customizations.")
        )
