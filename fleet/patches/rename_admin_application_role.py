import frappe


def execute():
    old_name = "Administrator Application"
    new_name = "Admin Application"
    if frappe.db.exists("Role", old_name):
        frappe.rename_doc("Role", old_name, new_name, force=True,
                          merge=bool(frappe.db.exists("Role", new_name)))
    elif not frappe.db.exists("Role", new_name):
        frappe.get_doc({"doctype": "Role", "role_name": new_name, "desk_access": 1}).insert(ignore_permissions=True)
    frappe.clear_cache()
