from fleet.custom_py.warehouse_company import global_stock_company
import re

import frappe
from frappe.utils.password import update_password

_NRC_RE = re.compile(r"^\d{6}/\d{2}/\d$")

ROLE_MAP = {
    "Technician":    ["Technician", "Material Transfer User"],
    "Support":       ["Support Team", "CRM Team", "Material Transfer User"],
    "Administrator": ["Fleet Administrator"],
    "Manager":       ["Fleet Manager", "Material Transfer User", "Stock Manager", "Support Team"],
}

# Designations that don't need a physical warehouse (office/admin roles)
_NO_WAREHOUSE = {"Administrator", "Manager"}


def _get_employee_designations(doc):
    """Return unique ordered designations from custom_designations, falling back to designation."""
    designations = []
    if doc.get("custom_designations"):
        designations = [row.designation for row in doc.custom_designations if row.designation]

    # Fallback for records that only have the standard single designation field set
    if not designations and doc.get("designation"):
        designations = [doc.designation]

    return list(dict.fromkeys(designations))


def _get_roles_for_designations(doc, designations):
    """Merge roles for all selected designations, skipping roles that do not exist."""
    roles = []
    for des in designations:
        mapped = ROLE_MAP.get(des, [])
        if not mapped:
            frappe.log_error(
                f"No roles mapped for designation: {des} (Employee: {doc.name})",
                "sync_user_with_employee"
            )
        for role in mapped:
            if role not in roles:
                if frappe.db.exists("Role", role):
                    roles.append(role)
                else:
                    frappe.log_error(
                        f"Role '{role}' does not exist in system (Employee: {doc.name})",
                        "sync_user_with_employee"
                    )
    return roles


def validate_employee(doc, method):
    designations = _get_employee_designations(doc)
    if doc.get("custom_designations") and designations:
        doc.designation = designations[0]
    elif doc.designation and not doc.get("custom_designations"):
        doc.append("custom_designations", {"designation": doc.designation})

    if doc.company_email:
        duplicate = frappe.db.get_value(
            "Employee",
            {"company_email": doc.company_email, "name": ["!=", doc.name]},
            "name"
        )
        if duplicate:
            frappe.throw(
                f"Company email <b>{doc.company_email}</b> is already used by employee "
                f"<b>{duplicate}</b>. Please enter a different email.",
                title="Duplicate Email"
            )

    if doc.custom_national_registration_card_no:
        if not _NRC_RE.match(doc.custom_national_registration_card_no):
            frappe.throw(
                "National Registration Card No. must be in the format <b>######/##/#</b> "
                "(e.g., 123456/78/9).",
                title="Invalid NRC Format"
            )

        duplicate = frappe.db.get_value(
            "Employee",
            {
                "custom_national_registration_card_no": doc.custom_national_registration_card_no,
                "name": ["!=", doc.name]
            },
            "name"
        )
        if duplicate:
            frappe.throw(
                f"NRC number <b>{doc.custom_national_registration_card_no}</b> is already used by employee "
                f"<b>{duplicate}</b>. Please enter a different NRC number.",
                title="Duplicate NRC Number"
            )


def sync_user_with_employee(doc, method):
    if not doc.company_email:
        return

    if frappe.flags.get("syncing_employee_user"):
        return
    frappe.flags.syncing_employee_user = True

    try:
        linked_user = doc.user_id or frappe.db.get_value("Employee", doc.name, "user_id")
        user_by_email = frappe.db.get_value("User", {"email": doc.company_email}, "name")

        if linked_user:
            _update_user(doc, linked_user)
        elif user_by_email:
            _update_user(doc, user_by_email)
        else:
            _create_user(doc)

    finally:
        frappe.flags.syncing_employee_user = False


def _create_user(doc):
    user_doc = frappe.new_doc("User")
    user_doc.email = doc.company_email
    user_doc.first_name = doc.first_name
    user_doc.middle_name = doc.middle_name
    user_doc.last_name = doc.last_name
    user_doc.gender = doc.gender
    user_doc.birth_date = doc.date_of_birth
    user_doc.mobile_no = doc.cell_number
    user_doc.username = (doc.custom_national_registration_card_no or "").replace("/", "")
    user_doc.enabled = 1 if doc.status == "Active" else 0
    user_doc.send_welcome_email = 0
    user_doc.module_profile = "Fleet"
    user_doc.default_workspace = "Fleet Track"
    user_doc.simultaneous_sessions = 1

    # Assign designation roles BEFORE insert.
    # NOTE: "Employee" role is intentionally NOT added here — ERPNext strips it during
    # insert because no Employee has user_id pointing to this user yet.
    # It is added below after db_set links the Employee record.
    designations = _get_employee_designations(doc)
    user_doc.custom_designations = ", ".join(designations)
    designation_roles = _get_roles_for_designations(doc, designations)
    for role in designation_roles:
        user_doc.append("roles", {"role": role})

    # Expose employee context so on_update_user_roles can read the correct
    # employee name and company before db_set has linked Employee → User.
    frappe.flags.employee_context = {"name": doc.name, "company": doc.company}
    try:
        user_doc.insert(ignore_permissions=True)
    finally:
        frappe.flags.employee_context = None

    # Link Employee → User first so ERPNext validation passes for the Employee role
    doc.db_set("user_id", user_doc.name)

    # Now add the Employee role — ERPNext will find the linked Employee and keep it
    user_doc.reload()
    user_doc.append("roles", {"role": "Employee"})
    user_doc.save(ignore_permissions=True)

    if any(d not in _NO_WAREHOUSE for d in designations):
        _update_warehouse_user(doc.name)

    if "Support" in designations and not (set(designations) & _NO_WAREHOUSE):
        _create_own_record_permissions(user_doc.name, doc.name)

    frappe.msgprint(
        f'User <a href="/app/user/{user_doc.name}" target="_blank">'
        f'<b>{user_doc.name}</b></a> Created Successfully'
    )


def _create_own_record_permissions(user_email, employee_name):
    """Create User Permissions so a Support user can only see their own Employee and User records."""
    for allow, for_value in (("Employee", employee_name), ("User", user_email)):
        perm = frappe.new_doc("User Permission")
        perm.user = user_email
        perm.allow = allow
        perm.for_value = for_value
        perm.apply_to_all_doctypes = 0
        perm.applicable_for = allow
        perm.insert(ignore_permissions=True)


def _update_user(doc, current_user_name):
    new_email = doc.company_email

    # Rename User doc if email changed (User name = email in Frappe)
    if current_user_name != new_email:
        frappe.rename_doc(
            "User",
            current_user_name,
            new_email,
            force=True,
            merge=False
        )
        current_user_name = new_email  # Now points to renamed doc

    user_doc = frappe.get_doc("User", current_user_name)
    user_doc.email = new_email
    user_doc.first_name = doc.first_name
    user_doc.middle_name = doc.middle_name
    user_doc.last_name = doc.last_name
    user_doc.gender = doc.gender
    user_doc.birth_date = doc.date_of_birth
    user_doc.mobile_no = doc.cell_number
    user_doc.username = (doc.custom_national_registration_card_no or "").replace("/", "")
    user_doc.enabled = 1 if doc.status == "Active" else 0

    # Update roles inline — avoids a second save from update_roles()
    # "Employee" is always managed here so it stays in sync
    managed_roles = {"Employee"} | {role for role_list in ROLE_MAP.values() for role in role_list}
    for r in list(user_doc.roles):
        if r.role in managed_roles:
            user_doc.remove(r)

    designations = _get_employee_designations(doc)
    user_doc.custom_designations = ", ".join(designations)
    designation_roles = _get_roles_for_designations(doc, designations)
    roles = ["Employee"] + designation_roles
    for role in roles:
        user_doc.append("roles", {"role": role})

    # Single save covers all field updates + role changes
    user_doc.save(ignore_permissions=True)

    if doc.user_id != current_user_name:
        doc.db_set("user_id", current_user_name)

    if any(d not in _NO_WAREHOUSE for d in designations):
        _update_warehouse_user(doc.name)

    frappe.msgprint(
        f'User <a href="/app/user/{current_user_name}" target="_blank">'
        f'<b>{current_user_name}</b></a> Updated Successfully'
    )


@frappe.whitelist()
def change_employee_user_password(employee: str, new_password: str):
    allowed = {"System Manager", "Fleet Administrator", "Fleet Manager"}
    user_id = frappe.db.get_value("Employee", employee, "user_id")
    is_own = user_id and frappe.session.user == user_id
    if frappe.session.user != "Administrator" and not is_own and not (allowed & set(frappe.get_roles())):
        frappe.throw("Not permitted.", frappe.PermissionError)

    if not user_id:
        frappe.throw("No user account is linked to this employee.")

    if len(new_password) < 6:
        frappe.throw("Password must be at least 6 characters.")

    update_password(user_id, new_password)
    return {"message": "Password updated successfully."}


def _update_warehouse_user(employee_name):
    """Ensure the Warehouse linked to this employee has custom_employee set."""
    warehouse = frappe.db.get_value("Warehouse", {"custom_employee": employee_name, "company": global_stock_company()}, "name")

    if not warehouse:
        # Warehouse may have been created before user_id was saved on Employee.
        # Try to find it by name pattern and backfill custom_employee.
        employee = frappe.get_doc("Employee", employee_name)
        full_name = " ".join(filter(None, [employee.first_name, employee.middle_name, employee.last_name])).strip()
        company = global_stock_company()
        company_abbr = frappe.db.get_value("Company", company, "abbr")
        warehouse_name = f"{full_name} - {company_abbr}"
        if frappe.db.exists("Warehouse", warehouse_name):
            frappe.db.set_value("Warehouse", warehouse_name, "custom_employee", employee_name)
            warehouse = warehouse_name

    if warehouse:
        frappe.msgprint(f'Warehouse <b>{warehouse}</b> linked to employee <b>{employee_name}</b>')
