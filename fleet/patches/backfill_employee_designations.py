import frappe


def execute():
    if not frappe.db.table_exists("Employee Designation Item"):
        return

    employees = frappe.get_all(
        "Employee",
        filters={"designation": ["is", "set"]},
        fields=["name", "designation"],
    )
    for emp in employees:
        exists = frappe.db.exists(
            "Employee Designation Item",
            {"parent": emp.name, "parenttype": "Employee", "parentfield": "custom_designations"},
        )
        if exists:
            continue
        frappe.get_doc(
            {
                "doctype": "Employee Designation Item",
                "parent": emp.name,
                "parenttype": "Employee",
                "parentfield": "custom_designations",
                "idx": 1,
                "designation": emp.designation,
            }
        ).insert(ignore_permissions=True)
