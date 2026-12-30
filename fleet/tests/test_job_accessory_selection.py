"""Offline tests for Fleet's serial-based Desk and technician API contract."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
from jinja2 import Environment

from fleet.custom_py import accessory_units as units
from fleet.v2 import task_v2


class TestJobAccessorySelection(unittest.TestCase):
	def setUp(self):
		self.db = Mock()
		self.db.has_column.return_value = True
		self.db.exists.return_value = True
		self.db.get_single_value.return_value = "Company"
		self.doc = SimpleNamespace(
			name="JOB",
			status="In Progress",
			assigned_technician="EMP",
			customer="Customer",
			technician_warehouse="Tech",
			customer_warehouse="Customer WH",
			vehicle_number="CAR",
			task_type="Accessory",
			flags=frappe._dict(),
			item_installed_removed=[],
			removal_items=[],
			make=None,
			model=None,
			color=None,
			type=None,
			is_chargeable=1,
			save=Mock(),
			chargeable_reason=None,
			chargeable_reason_description=None,
		)
		self.doc.get = lambda key: getattr(self.doc, key, None)
		self.doc.append = lambda field, row: getattr(self.doc, field).append(frappe._dict(row))
		for mock in (
			patch("frappe.db", self.db),
			patch("frappe.throw", side_effect=frappe.ValidationError),
			patch.object(units, "_", lambda text: text),
			patch("frappe.get_doc", return_value=self.doc),
			patch("frappe.get_all", return_value=[]),
			patch("frappe.get_cached_value", return_value="Panic Button"),
			patch("frappe.has_permission", return_value=True),
			patch("fleet.custom_py.permissions.job_has_permission", return_value=True),
			patch("fleet.custom_py.completion_lock.assert_job_open"),
			patch("frappe.publish_realtime"),
			patch.object(task_v2, "_get_auth", return_value=("EMP", None)),
			patch.object(task_v2, "_post_job_update_message"),
		):
			mock.start()
			self.addCleanup(mock.stop)

	def test_bulk_and_legacy_rows(self):
		legacy = {"item": "GPS"}
		single = {"item": "PB", "serial_no": "PB_00003"}
		bulk = {"item": "PB", "serial_nos": ["PB_00001", "PB_00002"], "move_to": "New Vehicle"}
		result = units.expand_serial_rows([legacy, single, bulk])
		self.assertEqual(result[:2], [legacy, single])
		self.assertEqual([r["serial_no"] for r in result[2:]], bulk["serial_nos"])
		self.assertTrue(all(r["move_to"] == "New Vehicle" and "serial_nos" not in r for r in result[2:]))
		for invalid in ([], "PB_00001", ["PB_00001"] * 2, ["IM-001"], [{}]):
			with self.assertRaises(frappe.ValidationError):
				units.expand_serial_rows([{**bulk, "serial_nos": invalid}])
		for extra in ({"qty": 2}, {"serial_no": "PB_00001"}):
			with self.assertRaises(frappe.ValidationError):
				units.expand_serial_rows([{**bulk, **extra}])
		with (
			patch("frappe.get_cached_value", return_value="GPS Device"),
			self.assertRaises(frappe.ValidationError),
		):
			units.expand_serial_rows([bulk])

	def test_mobile_save_serials_without_qty(self):
		self.db.get_value.return_value = frappe._dict(
			name="CAR",
			custom_customer="Customer",
			item_name="Button",
			custom_item_type="Panic Button",
			brand="Brand",
		)
		self.db.get_all.return_value = []
		numbers = ["PB_00001", "PB_00002"]
		for kind in ("Installation", "Accessory", "Checkup", "Re-Installation", "Removal"):
			with self.subTest(kind=kind):
				self.doc.task_type = kind
				response = task_v2.update_job(
					job="JOB", set_items=json.dumps([{"item": "PB", "serial_nos": numbers}])
				)
				self.assertEqual(response["status"], "success")
				rows = response["item_installed_removed"]
				self.assertEqual([row["serial_no"] for row in rows], numbers)
				self.assertTrue(all("qty" not in row for row in rows))
				if kind == "Removal":
					self.assertEqual([row["serial_no"] for row in response["removal_items"]], numbers)
					self.assertTrue(all(row["destination"] == "Technician" for row in rows))
		self.assertEqual(self.doc.save.call_count, 5)

	def test_swap_returns_one_serial_and_reuses_another_of_the_same_item(self):
		self.doc.task_type = "Swap"
		self.doc.new_vehicle_number = "NEW"
		self.doc.swap_make = self.doc.swap_model = self.doc.swap_color = self.doc.swap_type = None
		self.doc.items = []
		self.doc.reload = Mock()
		self.db.exists.side_effect = lambda dt, *args, **kwargs: dt == "Job"
		self.db.get_all.return_value = [
			frappe._dict(item="PB", serial_no=number, item_type="Panic Button")
			for number in ["PB_00001", "PB_00002"]
		]

		def get_value(dt, *args, **kwargs):
			if dt == "Bin":
				return 2
			return frappe._dict(
				name="CAR",
				custom_customer="Customer",
				item_name="Button",
				custom_item_type="Panic Button",
				brand="Brand",
			)

		self.db.get_value.side_effect = get_value
		result = task_v2.update_job(
			"JOB",
			asset_mapping=[
				{"item": "PB", "serial_nos": ["PB_00001"], "move_to": "New Vehicle"},
				{"item": "PB", "serial_nos": ["PB_00002"], "move_to": "My Assets"},
			],
			new_assets=[{"item": "PB", "serial_nos": ["PB_00003", "PB_00004"]}],
		)
		self.assertEqual([row["serial_no"] for row in result["items"]], ["PB_00001", "PB_00003", "PB_00004"])
		self.assertEqual(
			[row["serial_no"] for row in result["item_installed_removed"]], ["PB_00001", "PB_00002"]
		)

	def test_options_are_bound_to_job_warehouse_and_vehicle(self):
		self.doc.task_type = "Swap"
		self.doc.append(
			"item_installed_removed",
			{"item": "PB", "serial_no": "PB_00004", "installed_or_removed": "Removed"},
		)
		self.doc.items = [frappe._dict(items="PB", serial_no="PB_00004", source="Old Vehicle")]
		self.db.get_values.side_effect = [["PB"], [("PB_00004", "PB")]]
		self.db.get_value.side_effect = ["Company", "Customer", "Company"]
		self.db.sql.side_effect = [[("PB_00002",)], []]
		item = frappe._dict(name="PB", item_name="Button", custom_item_type="Panic Button", brand="Brand")
		labels = [frappe._dict(item_code="PB", name=f"PB_{i:05}") for i in range(1, 5)]
		with patch("frappe.get_list", side_effect=[[item], labels[:3], [item], labels[3:]]) as fetch:
			result = task_v2.get_job_accessories("JOB")
		self.assertEqual([r["installed_or_removed"] for r in result["selected"]], ["Removed", "Installed"])
		self.assertEqual([r["serial_no"] for r in result["selected"]], ["PB_00004"] * 2)
		self.assertEqual(result["technician"][0]["serial_nos"], ["PB_00001", "PB_00003"])
		self.assertEqual(result["vehicle"][0]["serial_nos"], ["PB_00004"])
		self.assertEqual(fetch.call_args_list[1].kwargs["filters"]["warehouse"], "Tech")
		self.assertEqual(fetch.call_args_list[3].kwargs["filters"]["name"], ["in", ["PB_00004"]])
		self.assertEqual(self.db.sql.call_args.args[1]["vehicle"], "CAR")
		self.assertEqual(self.db.sql.call_args.args[1]["job"], "JOB")

	def test_unassigned_technician_gets_no_options(self):
		self.db.exists.return_value = False
		with patch.object(task_v2, "_error", side_effect=lambda status, *args: status):
			self.assertEqual(task_v2.get_job_accessories("JOB"), 404)
		self.db.get_values.assert_not_called()

	def test_invoice_print_shows_serials_and_counts_installation_lines(self):
		path = Path(__file__).parents[1] / "fleet/print_format/sales_invoice/sales_invoice.json"
		html = json.loads(path.read_text())["html"]
		section = html[html.index("{%- set installation = namespace") : html.rindex("</div>")]
		line = dict(
			custom_is_installation=1,
			custom_vehicle="CAR",
			item_name="Installation",
			qty=1,
			rate=20,
			get_formatted=lambda *args: "20",
		)
		items = [
			frappe._dict(**line, custom_accessory_serial_no=number)
			for number in ("PB_00001", "PB_00002", "IM-001")
		]
		items.extend([frappe._dict(**line, custom_waived=1), frappe._dict(qty=4, custom_is_subscription=1)])
		output = Environment().from_string(section).render(doc={"items": items}, _=lambda s: s)
		self.assertIn("Total Installation Qty</strong> 3", output)
		for number in ("PB_00001", "PB_00002", "IM-001"):
			self.assertEqual(output.count(number), 1)
