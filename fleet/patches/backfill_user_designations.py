import frappe


def execute():
    if not frappe.db.has_column("User", "custom_designations"):
        from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

        create_custom_fields(
            {
                "User": [
                    {
                        "fieldname": "custom_designations",
                        "fieldtype": "Data",
                        "label": "Designations",
                        "insert_after": "full_name",
                        "in_list_view": 1,
                        "in_standard_filter": 1,
                        "in_global_search": 1,
                        "in_preview": 1,
                        "read_only": 1,
                        "description": "Synced from linked Employee Designations",
                    }
                ]
            },
            update=False,
        )

    employees = frappe.get_all(
        "Employee",
        filters={"user_id": ["is", "set"]},
        fields=["name", "user_id", "designation"],
    )
    for emp in employees:
        if not frappe.db.exists("User", emp.user_id):
            continue
        designations = []
        if frappe.db.table_exists("Employee Designation Item"):
            designations = frappe.get_all(
                "Employee Designation Item",
                filters={
                    "parent": emp.name,
                    "parenttype": "Employee",
                    "parentfield": "custom_designations",
                },
                pluck="designation",
                order_by="idx asc",
            )
        designations = [d for d in designations if d]
        if not designations and emp.designation:
            designations = [emp.designation]
        value = ", ".join(dict.fromkeys(designations))
        if value:
            frappe.db.set_value("User", emp.user_id, "custom_designations", value, update_modified=False)
