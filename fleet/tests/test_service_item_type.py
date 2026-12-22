import frappe
from frappe.tests import IntegrationTestCase


class TestServiceItemType(IntegrationTestCase):
    def setUp(self):
        previous = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous)
        self.addCleanup(frappe.db.rollback)

    def test_service_type_preserves_original_item_group_and_name(self):
        code = "TEST-SERVICE-" + frappe.generate_hash(length=8)
        item = frappe.get_doc({
            "doctype": "Item", "item_code": code, "item_name": "Temperature Service",
            "item_group": "Temperature", "custom_item_type": "Services",
            "stock_uom": "Nos", "is_stock_item": 0, "is_sales_item": 1,
            "include_item_in_manufacturing": 0,
        }).insert()
        item.reload()
        self.assertEqual((item.name, item.item_name, item.item_group, item.custom_item_type),
                         (code, "Temperature Service", "Temperature", "Services"))
        item.save()
        self.assertEqual(item.item_group, "Temperature")

    def test_service_type_rejects_stock_items(self):
        code = "TEST-STOCK-SERVICE-" + frappe.generate_hash(length=8)
        item = frappe.get_doc({
            "doctype": "Item", "item_code": code, "item_name": code,
            "item_group": "Temperature", "custom_item_type": "Services",
            "stock_uom": "Nos", "is_stock_item": 1,
        })
        with self.assertRaisesRegex(frappe.ValidationError, "cannot maintain stock"):
            item.insert()
