import frappe
from frappe.tests import IntegrationTestCase

from fleet.override.item import generate_item_details


class TestItemImportOpeningStock(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        previous_import = frappe.flags.in_import
        previous_meta = frappe.flags.get("item_import_meta")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.flags.update, {"in_import": previous_import, "item_import_meta": previous_meta})
        frappe.set_user("Administrator")
        self.code = "MASTER-ONLY-" + frappe.generate_hash(length=8)

    def item(self):
        return frappe.get_doc({"doctype": "Item", "item_code": self.code,
            "item_name": self.code, "item_group": "GPS Device", "custom_item_type": "GPS Device",
            "stock_uom": "Nos", "is_stock_item": 1, "opening_stock": 1, "valuation_rate": 250})

    def test_master_only_import_creates_item_without_stock_or_gl(self):
        frappe.flags.in_import = True
        frappe.flags.item_import_meta = {"skip_opening_stock": True}
        before_gl = frappe.db.count("GL Entry")
        doc = self.item().insert()
        self.assertEqual(doc.opening_stock, 0)
        self.assertEqual(doc.valuation_rate, 250)
        self.assertTrue(frappe.db.exists("Item", doc.name))
        self.assertFalse(frappe.db.exists("Stock Ledger Entry", {"item_code": doc.name}))
        self.assertFalse(frappe.db.exists("Stock Reconciliation Item", {"item_code": doc.name}))
        self.assertEqual(frappe.db.count("GL Entry"), before_gl)

    def test_import_with_purchase_entry_keeps_opening_stock(self):
        frappe.flags.in_import = True
        frappe.flags.item_import_meta = {"skip_opening_stock": False}
        doc = self.item()
        generate_item_details(doc)
        self.assertEqual(doc.opening_stock, 1)

    def test_manual_item_keeps_opening_stock(self):
        frappe.flags.in_import = False
        frappe.flags.item_import_meta = {"skip_opening_stock": True}
        doc = self.item()
        generate_item_details(doc)
        self.assertEqual(doc.opening_stock, 1)
