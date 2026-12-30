"""Allow Support Team to transfer installed items for completed Jobs."""

import frappe


CONDITION = (
    'doc.purpose == "Technician to Customer" and doc.job '
    'and frappe.db.get_value("Job", doc.job, "status") == "Completed" '
    'and frappe.db.get_value("Job", doc.job, "technician_warehouse") == doc.source '
    'and frappe.db.get_value("Job", doc.job, "customer_warehouse") == doc.target'
)


def execute():
    name = frappe.db.get_value("Workflow", {"document_type": "Material Transfer", "is_active": 1}, "name")
    if not name:
        return
    workflow = frappe.get_doc("Workflow", name)
    changed = False
    for state, action, next_state in (
        ("Initiated", "Transfer Material", "Approval Pending"),
        ("Approval Pending", "Approve", "Approved"),
    ):
        exists = any(row.state == state and row.action == action and row.allowed == "Support Team"
                     and row.condition == CONDITION for row in workflow.transitions)
        if not exists:
            workflow.append("transitions", {"state": state, "action": action, "next_state": next_state,
                                           "allowed": "Support Team", "allow_self_approval": 1,
                                           "condition": CONDITION})
            changed = True
    if changed:
        workflow.save(ignore_permissions=True)
        frappe.clear_cache(doctype="Material Transfer")
