"""Exercise the actual lookup SQL against both child table layouts without a site."""

import re
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe

from fleet.fleet.doctype.material_transfer import material_transfer as mt


class TestMaterialTransferSearch(unittest.TestCase):
	def setUp(self):
		self.conn = sqlite3.connect(":memory:")
		self.addCleanup(self.conn.close)
		self.conn.executescript("""
			CREATE TABLE tabItem (name, item_name, item_group, disabled, is_stock_item, custom_is_locked);
			CREATE TABLE tabBin (item_code, warehouse, actual_qty);
			CREATE TABLE `tabMaterial Transfer` (name, docstatus, workflow_state);
			CREATE TABLE `tabMaterial Transfer Item` (parent, item);
			INSERT INTO tabItem VALUES ('GPS', 'GPS', 'Devices', 0, 1, 0),
				('PB', 'Button', 'Panic Button', 0, 1, 0), ('EMPTY', 'Empty', 'Devices', 0, 1, 0);
			INSERT INTO tabBin VALUES ('GPS', 'Stores - TT', 1), ('PB', 'Stores - TT', 3),
				('EMPTY', 'Stores - TT', 0);
			INSERT INTO `tabMaterial Transfer` VALUES ('MT-1', 0, 'Approval Pending');
			INSERT INTO `tabMaterial Transfer Item` VALUES ('MT-1', 'GPS');
		""")
		self.db = Mock()
		self.db.has_column.return_value = False
		self.db.sql.side_effect = self.execute
		db_patch = patch("frappe.db", self.db)
		db_patch.start()
		self.addCleanup(db_patch.stop)

	def execute(self, query, params):
		# Adapt the driver's placeholders only. Missing columns still fail at SQL compilation.
		query = re.sub(r"%\((\w+)\)s", r":\1", query).replace("%s", "?")
		return self.conn.execute(query, params).fetchall()

	def search(self, warehouse="Stores - TT"):
		rows = mt.get_items_in_warehouse(
			"Item", "", "name", 0, 10, {"warehouse": warehouse, "purpose": "Material Issue"}
		)
		return [r[0] for r in rows]

	def test_before_sync_search_and_barcode_respect_whole_item_reservation(self):
		self.assertEqual(self.search(), ["PB"])
		self.assertEqual(self.search(None), ["EMPTY", "PB"])
		self.assertEqual(mt.is_item_pending_approval("GPS"), "MT-1")
		self.assertIsNone(mt.is_item_pending_approval("GPS", "MT-1"))

	def test_after_sync_one_reserved_serial_does_not_hide_other_units(self):
		self.conn.execute("ALTER TABLE `tabMaterial Transfer Item` ADD COLUMN serial_no")
		self.conn.execute("INSERT INTO `tabMaterial Transfer Item` VALUES ('MT-1', 'PB', 'PB_00001')")
		self.db.has_column.return_value = True
		self.assertEqual(self.search(), ["PB"])
		self.assertIsNone(mt.is_item_pending_approval("PB"))
		self.assertEqual(mt.is_item_pending_approval("GPS"), "MT-1")
		self.conn.execute("UPDATE `tabMaterial Transfer Item` SET serial_no = '' WHERE item = 'GPS'")
		self.assertEqual(self.search(), ["PB"])

	def test_partial_sync_blocks_serialized_transfer_before_reservation_queries(self):
		self.db.has_column.side_effect = lambda dt, column: dt == "Material Transfer Item"
		doc = SimpleNamespace(
			items=[frappe._dict(item="PB", serial_no="PB_00001")], workflow_state="Initiated"
		)
		with (
			patch("frappe.get_cached_value", return_value="Panic Button"),
			patch.object(mt.accessory_units, "_", lambda message: message),
			patch("frappe.throw", side_effect=frappe.ValidationError) as throw,
			self.assertRaises(frappe.ValidationError),
		):
			mt.accessory_units.validate_transfer(doc)
		message = throw.call_args.args[0]
		self.assertIn("Job Item, Swap Items, Vehicle Item", message)
		self.assertNotIn("Material Transfer Item", message)
		self.db.sql.assert_not_called()

	def test_before_sync_lock_refresh_uses_only_existing_fields(self):
		doc = SimpleNamespace(name="MT-2", items=[frappe._dict(item="GPS")], workflow_state="Initiated")
		with (
			patch("frappe.get_all", return_value=["GPS"]) as fetch,
			patch.object(mt, "_set_items_locked") as lock,
		):
			mt.MaterialTransfer.sync_item_lock_state(doc)
		self.assertEqual(fetch.call_args.kwargs["filters"], {"parent": "MT-2"})
		lock.assert_called_once_with({"GPS"}, 1)

	def test_picker_limits_units_to_visible_stock_and_excludes_open_claims(self):
		self.conn.executescript("""
			ALTER TABLE `tabMaterial Transfer Item` ADD COLUMN serial_no;
			INSERT INTO `tabMaterial Transfer Item` VALUES ('MT-1', 'PB', 'PB_00001');
			CREATE TABLE tabJob (name, status);
			INSERT INTO tabJob VALUES ('one', 'In Progress'), ('two', 'Completed');
			CREATE TABLE `tabJob Item` (parent, serial_no);
			INSERT INTO `tabJob Item` VALUES ('one', 'PB_00002'), ('two', 'PB_00005');
			CREATE TABLE `tabSwap Items` (parent, serial_no);
			INSERT INTO `tabSwap Items` VALUES ('one', 'PB_00003');
			CREATE TABLE `tabVehicle Item` (status, serial_no, parent);
			INSERT INTO `tabVehicle Item` VALUES ('Installed', 'PB_00004', 'CAR'), ('Removed', 'PB_00006', 'CAR');
		""")
		visible = [f"PB_{i:05}" for i in range(1, 7)]

		def execute(query, params):
			self.assertEqual(params["serials"], tuple(visible))
			bindings = {f"n{i}": serial for i, serial in enumerate(visible)}
			markers = "(" + ",".join(":" + k for k in bindings) + ")"
			bindings.update(job=params["job"], vehicle=params["vehicle"])
			return self.execute(query.replace("%(serials)s", markers), bindings)

		self.db.sql.side_effect = execute
		self.db.has_column.return_value = True
		self.db.get_single_value.return_value = self.db.get_value.return_value = "Company"
		item = frappe._dict(name="PB", custom_item_type="Panic Button")
		with (
			patch("frappe.has_permission", return_value=True),
			patch("frappe.get_list", side_effect=[[item], visible]) as fetch,
		):
			result = mt.accessory_units.transfer_options("PB", "Stores - TT")
		self.assertEqual(result["serials"], ["PB_00005", "PB_00006"])
		self.assertEqual(
			mt.accessory_units._blocked_serials(visible, job="one", vehicle="CAR"),
			{"PB_00001"},
		)
		self.assertEqual(fetch.call_args.args[0], "Serial No")
		self.assertEqual(
			fetch.call_args.kwargs["filters"],
			{
				"company": "Company",
				"warehouse": "Stores - TT",
				"item_code": "PB",
				"status": "Active",
			},
		)

	def test_picker_denies_unrelated_items_or_inaccessible_warehouse(self):
		self.db.get_single_value.return_value = self.db.get_value.return_value = "Company"
		with (
			patch.object(mt.accessory_units, "_", lambda message: message),
			patch("frappe.throw", side_effect=frappe.ValidationError),
			patch("frappe.get_list", return_value=[frappe._dict(custom_item_type="GPS Device")]) as fetch,
			patch("frappe.has_permission", side_effect=[True, False, True, True, True, True]),
		):
			with self.assertRaises(frappe.ValidationError):
				mt.accessory_units.transfer_options("PB", "Forbidden")
			fetch.assert_not_called()
			with self.assertRaises(frappe.ValidationError):
				mt.accessory_units.transfer_options("GPS", "Stores - TT")
			self.assertEqual(fetch.call_count, 1)
			self.db.get_value.return_value = "Other Company"
			with self.assertRaises(frappe.ValidationError):
				mt.accessory_units.transfer_options("PB", "Other")
			self.assertEqual(fetch.call_count, 1)
		self.db.sql.assert_not_called()

	def test_approval_checks_combined_quantity_of_selected_accessories(self):
		doc = SimpleNamespace(
			items=[frappe._dict(item="PB", serial_no=number) for number in ("PB_00001", "PB_00002")],
			source="Stores - TT",
			target="Tech",
			workflow_state="Approved",
			purpose="Material Issue",
			company="Company",
			job=None,
			name="MT-2",
		)
		self.db.has_column.return_value = True
		self.db.get_value.return_value = 1
		with (
			patch("frappe.get_cached_value", return_value="Panic Button"),
			patch("frappe.has_permission", return_value=True),
			patch("frappe.get_roles", return_value=["Support Team"]),
			patch.object(mt.accessory_units, "_", lambda message: message),
			patch("frappe.throw", side_effect=frappe.ValidationError),
			patch.object(mt.accessory_units, "check_stock"),
			patch.object(mt.accessory_units, "_check_reservation"),
			patch.object(mt.accessory_units, "_installed_on", return_value=None),
		):
			with self.assertRaises(frappe.ValidationError):
				mt.accessory_units.validate_transfer(doc)
			self.db.get_value.assert_called_once_with(
				"Bin", {"item_code": "PB", "warehouse": "Stores - TT"}, "actual_qty", for_update=True
			)
			self.db.get_value.return_value = 2
			mt.accessory_units.validate_transfer(doc)
