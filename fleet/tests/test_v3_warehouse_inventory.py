import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.warehouse_company import global_stock_company
from fleet.v3.inventory_v3 import get_my_warehouse_inventory


class TestV3WarehouseInventory(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(frappe.db.rollback)
        frappe.set_user("Administrator")
        for group in ("SIM", "GPS Device"):
            frappe.db.set_value("Item Group", group, "custom_is_installation", 1)
        self.user = "v3-inventory-test@example.com"
        self.employee = "TEST-V3-INVENTORY-EMP"
        self.warehouse = "TEST-V3-INVENTORY-WH"
        # Isolated stock fixtures test the read API without posting stock transactions.
        frappe.get_doc({"doctype": "User", "name": self.user, "email": self.user,
                        "enabled": 1, "user_type": "System User"}).db_insert()
        frappe.get_doc({"doctype": "Has Role", "parent": self.user, "parenttype": "User",
                        "parentfield": "roles", "role": "Technician"}).db_insert()
        frappe.get_doc({"doctype": "Employee", "name": self.employee, "user_id": self.user}).db_insert()
        frappe.get_doc({"doctype": "Warehouse", "name": self.warehouse, "warehouse_name": self.warehouse,
                        "custom_employee": self.employee, "company": global_stock_company(),
                        "disabled": 0, "is_group": 0}).db_insert()

    def test_sim_groups_and_summary_match_without_changing_v2(self):
        from fleet.v2.inventory_v2 import get_my_warehouse_inventory as get_v2_inventory
        from fleet.v3.inventory_v3 import get_inventory

        self.stock("LOCAL", "Local", qty=2)
        self.stock("GPS", "IOT", "GPS Device")
        self.stock("DASHCAM", "IOT", "Dashcam")
        self.stock("DEVICE", item_type="GPS Device")
        frappe.set_user(self.user)
        result = get_inventory()
        groups = {group["item_type"]: group for group in result["groups"]}
        summary = {row["item_type"]: row["qty"] for row in result["summary"]}
        self.assertEqual(result["warehouse"], self.warehouse)
        for label, qty in (("SIM Local", 2), ("SIM IOT", 2), ("GPS Device", 1)):
            self.assertEqual(groups[label]["total_qty"], qty)
            self.assertEqual(summary[label], qty)
        self.assertIsNone(groups["SIM Local"]["items"][0]["custom_linked_device"])
        subgroups = {group["item_type"]: group for group in groups["SIM IOT"]["groups"]}
        self.assertEqual(set(subgroups), {"SIM IOT GPS Device", "SIM IOT Dashcam"})
        self.assertEqual(subgroups["SIM IOT GPS Device"]["total_qty"], 1)
        self.assertEqual(subgroups["SIM IOT Dashcam"]["total_qty"], 1)
        self.assertEqual(subgroups["SIM IOT Dashcam"]["items"][0]["custom_linked_device"], "Dashcam")
        self.assertNotIn("Local SIM", groups)
        self.assertNotIn("SIM IOT GPS Device", summary)
        v2_groups = {group["item_type"]: group for group in get_v2_inventory()["groups"]}
        self.assertEqual(v2_groups["SIM"]["total_qty"], 4)

    def test_excludes_locked_disabled_zero_stock_and_other_warehouse(self):
        for code, values in (("LOCKED", {"locked": 1}), ("DISABLED", {"disabled": 1}),
                             ("ZERO", {"qty": 0}), ("OTHER", {"warehouse": "TEST-OTHER-WH"})):
            self.stock(code, **values)
        frappe.set_user(self.user)
        result = get_my_warehouse_inventory()
        self.assertEqual(result["groups"], [])
        self.assertTrue(all(row["qty"] == 0 for row in result["summary"]))

    def test_unlinked_and_unclassified_sims_are_not_lost(self):
        self.stock("UNLINKED", "IOT")
        self.stock("UNSPECIFIED", None)
        frappe.set_user(self.user)
        result = get_my_warehouse_inventory()
        groups = {group["item_type"]: group for group in result["groups"]}
        self.assertEqual(groups["SIM IOT"]["groups"][0]["item_type"], "SIM IOT (Unlinked)")
        self.assertEqual(groups["SIM IOT"]["total_qty"], 1)
        self.assertEqual(groups["SIM (Unspecified)"]["total_qty"], 1)

    def test_card_view_combines_all_iot_devices_and_preserves_other_groups(self):
        from fleet.v3.inventory_v3 import card_view

        frappe.db.set_value("Item Group", "SIM", "custom_is_installation", 1)
        frappe.db.set_value("Item Group", "GPS Device", {"custom_is_installation": 1, "custom_is_subscription": 0})
        frappe.db.set_value("Item Group", "Temperature", "custom_is_installation", 0)
        self.stock("LOCAL", "Local", qty=2)
        self.stock("GPS", "IOT", "GPS Device", qty=3)
        self.stock("DASHCAM", "IOT", "Dashcam", qty=4)
        self.stock("LOCKED", "Local", locked=1, qty=10)
        self.stock("DEVICE", item_type="GPS Device", qty=5)
        self.stock("NON-INSTALLATION", item_type="Temperature", qty=6)
        frappe.set_user(self.user)
        result = card_view()
        cards = {row["item_group"]: row["qty"] for row in result["cards"]}
        self.assertNotIn("SIM", cards)
        self.assertEqual(cards["SIM Local"], 2)
        self.assertEqual(cards["SIM IOT"], 7)
        self.assertEqual(cards["GPS Device"], 5)
        self.assertNotIn("IOT Dashcam", cards)
        self.assertNotIn("Temperature", cards)
        groups = frappe.get_list("Item Group", filters={"custom_is_installation": 1}, pluck="name", limit_page_length=0)
        self.assertEqual(set(cards), (set(groups) - {"SIM"}) | {"SIM Local", "SIM IOT"})

    def test_card_view_without_warehouse_still_returns_zero_quantity_cards(self):
        from fleet.v3.inventory_v3 import card_view

        frappe.db.set_value("Item Group", "SIM", "custom_is_installation", 1)
        frappe.db.set_value("Warehouse", self.warehouse, "disabled", 1)
        frappe.set_user(self.user)
        result = card_view()
        self.assertIsNone(result["warehouse"])
        self.assertTrue(result["cards"])
        self.assertTrue(all(row["qty"] == 0 for row in result["cards"]))

    def test_card_view_excludes_all_sim_cards_when_installation_disabled(self):
        from fleet.v3.inventory_v3 import card_view

        frappe.db.set_value("Item Group", "SIM", "custom_is_installation", 0)
        self.stock("LOCAL", "Local", qty=2)
        frappe.set_user(self.user)
        cards = {row["item_group"] for row in card_view()["cards"]}
        self.assertFalse(cards.intersection({"SIM", "SIM Local", "SIM IOT"}))

    def test_inventory_excludes_unchecked_groups_from_summary_and_stock(self):
        from fleet.v3.inventory_v3 import get_inventory

        frappe.db.set_value("Item Group", "Temperature", "custom_is_installation", 0)
        self.stock("NON-INSTALLATION", item_type="Temperature", qty=6)
        self.stock("DEVICE", item_type="GPS Device", qty=1)
        frappe.set_user(self.user)
        result = get_inventory()
        self.assertNotIn("Temperature", {row["item_type"] for row in result["summary"]})
        self.assertNotIn("Temperature", {row["item_type"] for row in result["groups"]})
        self.assertIn("GPS Device", {row["item_type"] for row in result["summary"]})

    def test_inventory_excludes_sim_groups_when_installation_disabled(self):
        frappe.db.set_value("Item Group", "SIM", "custom_is_installation", 0)
        self.stock("LOCAL", "Local", qty=2)
        self.stock("IOT", "IOT", "GPS Device", qty=1)
        frappe.set_user(self.user)
        result = get_my_warehouse_inventory()
        for field in ("summary", "groups"):
            self.assertFalse({row["item_type"] for row in result[field]}.intersection({"SIM Local", "SIM IOT"}))

    def test_all_v3_endpoints_reject_guest_inside_the_function(self):
        from fleet.v3 import inventory_v3

        frappe.set_user("Guest")
        for name in ("get_installation_items", "get_linked_device_groups", "get_my_warehouse_inventory", "get_inventory", "card_view"):
            with self.subTest(endpoint=name):
                result = getattr(inventory_v3, name)()
                self.assertEqual(result["code"], "SESSION_EXPIRED")
                self.assertEqual(frappe.local.response["http_status_code"], 401)

    def test_all_v3_endpoints_reject_users_without_an_employee(self):
        from fleet.v3 import inventory_v3

        frappe.db.set_value("Employee", self.employee, "user_id", None)
        frappe.set_user(self.user)
        for name in ("get_installation_items", "get_linked_device_groups", "get_my_warehouse_inventory", "get_inventory", "card_view"):
            with self.subTest(endpoint=name):
                result = getattr(inventory_v3, name)()
                self.assertEqual(result["code"], "NO_EMPLOYEE")
                self.assertEqual(frappe.local.response["http_status_code"], 404)

    def stock(self, code, sim_type="Local", linked_device=None, item_type="SIM", qty=1,
              locked=0, disabled=0, warehouse=None):
        name = "TEST-V3-INVENTORY-" + code
        frappe.get_doc({"doctype": "Item", "name": name, "item_code": name, "item_name": name,
                        "item_group": item_type, "custom_item_type": item_type,
                        "custom_sim_type": sim_type, "custom_linked_device": linked_device,
                        "custom_is_locked": locked, "disabled": disabled, "stock_uom": "Nos"}).db_insert()
        frappe.get_doc({"doctype": "Bin", "item_code": name, "warehouse": warehouse or self.warehouse,
                        "actual_qty": qty, "stock_uom": "Nos"}).db_insert()
