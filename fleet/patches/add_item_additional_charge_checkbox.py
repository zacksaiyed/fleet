import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    create_custom_fields({
        "Item": [{
            "fieldname": "custom_is_additional_charge",
            "fieldtype": "Check",
            "label": "Additional Charges",
            "default": "0",
            "insert_after": "custom_item_type",
            "module": "Fleet",
        }]
    })
    frappe.db.sql(
        """UPDATE `tabItem` SET custom_is_additional_charge = 1
           WHERE custom_item_type = %s""",
        ("Additional Charge",),
    )

