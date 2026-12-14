"""Name the seven-day customer approval transition explicitly."""

import frappe


def execute():
    action = "Send for Customer Approval"
    if not frappe.db.exists("Workflow Action Master", action):
        frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(ignore_permissions=True)
    if not frappe.db.exists("Workflow", "Sales Invoice Approval Workflow"):
        return
    workflow = frappe.get_doc("Workflow", "Sales Invoice Approval Workflow")
    period = "(frappe.db.get_value('Customer', doc.customer, 'custom_external_approval_period_days') or frappe.db.get_value('Customer', frappe.db.get_value('Customer', doc.customer, 'custom_parent_customer'), 'custom_external_approval_period_days') or 0)"
    for row in workflow.transitions:
        if row.state != "In Review":
            continue
        if row.next_state == "Pending Customer Approval":
            row.action = action
            row.condition = period + " in (7, '7')"
        elif row.next_state == "Approved":
            row.condition = period + " not in (7, '7')"
    workflow.save(ignore_permissions=True)
    frappe.clear_cache(doctype="Sales Invoice")
