import frappe
from frappe.tests import IntegrationTestCase


class TestSIMLinkedDevice(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(frappe.db.rollback)
        frappe.set_user("Administrator")
        self.prefix = "TEST-SIM-LINK"
        root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["is", "not set"]}, "name")
        self.groups = {}
        for installation, subscription in ((0, 0), (1, 0), (0, 1), (1, 1)):
            group = frappe.get_doc({
                "doctype": "Item Group", "item_group_name": f"{self.prefix}-{installation}{subscription}",
                "parent_item_group": root, "custom_is_installation": installation,
                "custom_is_subscription": subscription,
            }).insert()
            self.groups[installation, subscription] = group.name

    def test_sim_item_saves_linked_group(self):
        item = self.sim_item(self.groups[1, 1]).insert()
        self.assertEqual(item.reload().custom_linked_device, self.groups[1, 1])

    def test_item_rejects_groups_missing_either_checkbox(self):
        for flags in ((0, 0), (1, 0), (0, 1)):
            with self.subTest(flags=flags), self.assertRaisesRegex(frappe.ValidationError, "Is Installation and Is Subscription"):
                self.sim_item(self.groups[flags]).insert()

    def test_non_sim_item_rejects_linked_device(self):
        item = self.sim_item(self.groups[1, 1])
        item.custom_item_type = "Services"
        with self.assertRaisesRegex(frappe.ValidationError, "only for SIM"):
            item.insert()

    def test_import_defaults_copy_to_sim_without_overwriting_row_value(self):
        from fleet.override.item import _inject_from_data_import

        self.addCleanup(frappe.flags.update, {"item_import_meta": frappe.flags.get("item_import_meta")})
        frappe.flags.item_import_meta = {
            "custom_item_type": "SIM", "custom_linked_device": self.groups[1, 1],
        }
        item = self.sim_item(None)
        _inject_from_data_import(item)
        self.assertEqual(item.insert().reload().custom_linked_device, self.groups[1, 1])
        item.custom_linked_device = self.groups[1, 0]
        _inject_from_data_import(item)
        self.assertEqual(item.custom_linked_device, self.groups[1, 0])

    def test_import_form_validates_linked_group(self):
        data_import = frappe.get_doc({
            "doctype": "Data Import", "reference_doctype": "Item", "import_type": "Insert New Records",
            "custom_item_type": "SIM", "custom_sim_type": "IOT", "custom_linked_device": self.groups[1, 1],
        }).insert()
        self.assertEqual(data_import.reload().custom_linked_device, self.groups[1, 1])
        data_import.custom_linked_device = self.groups[1, 0]
        with self.assertRaisesRegex(frappe.ValidationError, "Is Installation and Is Subscription"):
            data_import.save()

    def test_local_sim_clears_linked_device(self):
        item = self.sim_item(self.groups[1, 1])
        item.custom_sim_type = "Local"
        self.assertFalse(item.insert().reload().custom_linked_device)

    def test_switching_iot_to_local_clears_linked_device(self):
        item = self.sim_item(self.groups[1, 1]).insert()
        item.custom_sim_type = "Local"
        self.assertFalse(item.save().reload().custom_linked_device)

    def test_local_sim_import_ignores_linked_device_default(self):
        from fleet.override.item import _inject_from_data_import

        self.addCleanup(frappe.flags.update, {"item_import_meta": frappe.flags.get("item_import_meta")})
        frappe.flags.item_import_meta = {"custom_linked_device": self.groups[1, 1]}
        item = self.sim_item(None)
        item.custom_sim_type = "Local"
        _inject_from_data_import(item)
        self.assertFalse(item.custom_linked_device)

    def test_api_returns_local_sims_for_every_group(self):
        from fleet.v3.inventory_v3 import get_linked_device_groups

        if not frappe.db.exists("Employee", {"user_id": frappe.session.user}):
            frappe.get_doc({"doctype": "Employee", "name": "TEST-SIM-LINK-EMP", "user_id": frappe.session.user}).db_insert()
        second_group = self.groups[0, 1]
        frappe.db.set_value("Item Group", second_group, "custom_is_installation", 1)
        item = self.sim_item(None)
        item.custom_sim_type = "Local"
        item.insert()
        iot = self.sim_item(self.groups[1, 1])
        iot.item_code += "-IOT"
        iot.custom_serial_no += "-IOT"
        iot.insert()
        result = {row["item_group"]: row["sim_items"] for row in get_linked_device_groups()}
        self.assertIn(item.name, result[self.groups[1, 1]])
        self.assertIn(item.name, result[second_group])
        self.assertIn(iot.name, result[self.groups[1, 1]])
        self.assertNotIn(iot.name, result[second_group])
        self.assertNotIn(self.groups[1, 0], result)

    def sim_item(self, group):
        return frappe.get_doc({
            "doctype": "Item", "item_code": self.prefix, "item_name": self.prefix,
            "item_group": "SIM", "custom_item_type": "SIM", "custom_sim_type": "IOT",
            "custom_serial_no": self.prefix, "custom_linked_device": group,
            "stock_uom": "Nos", "is_stock_item": 0,
        })
