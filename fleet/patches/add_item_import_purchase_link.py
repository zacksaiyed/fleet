import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    create_custom_fields({"Data Import": [{
        "fieldname": "custom_purchase_invoice", "fieldtype": "Link", "label": "Purchase Invoice",
        "options": "Purchase Invoice", "insert_after": "custom_brand", "read_only": 1,
        "no_copy": 1, "depends_on": 'eval:doc.reference_doctype == "Item"', "module": "Fleet",
    }]})
