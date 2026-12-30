"""Offline checks for the technician's warehouse, job and vehicle card hierarchy."""

import unittest
from unittest.mock import Mock, patch

import frappe

from fleet.v3 import inventory_v3 as api
from fleet.v3.job_details import enrich_job_items


class TestAssetCards(unittest.TestCase):
	def setUp(self):
		self.masters = [
			frappe._dict(name="PB", item_group="Safety", custom_item_type="Panic Button"),
			frappe._dict(name="IM", item_group="Safety", custom_item_type="Immobilizer"),
			frappe._dict(name="LOCAL", item_group="SIM", custom_sim_type="Local"),
			frappe._dict(name="IOT1", item_group="SIM", custom_sim_type="IOT", custom_linked_device="GPS"),
			frappe._dict(name="IOT2", item_group="SIM", custom_sim_type="IOT", custom_linked_device="Camera"),
		]
		self.lookup = self.enterContext(patch("frappe.get_all", return_value=self.masters))

	def test_saved_job_preserves_units_and_groups_all_sections_in_one_lookup(self):
		job = {
			"item_installed_removed": [
				{
					"item_type": "Panic Button",
					"items": [{"item_code": "PB", "serial_no": s} for s in ("PB_00001", "PB_00002")],
				},
				{"item_type": "Immobilizer", "items": [{"item_code": "IM", "serial_no": "IM-001"}]},
			],
			"old_asset": [{"item": "IOT1"}, {"item": "IOT2"}, {"item": "LOCAL"}],
			"swap_items": [{"items": "IOT1", "source": "Technician"}],
			"removal_items": [{"item": "PB", "serial_no": "PB_00001", "destination": "Technician"}],
			"replaced_items": [{"old_asset": "PB", "new_asset": "IM"}],
		}
		enrich_job_items(job)
		self.lookup.assert_called_once()
		(group,) = job["item_installed_removed"]
		self.assertEqual((group["item_type"], group["total_qty"]), ("Safety", 3))
		self.assertEqual([row["serial_no"] for row in group["items"]], ["PB_00001", "PB_00002", "IM-001"])
		local, iot = job["old_asset_groups"]
		self.assertEqual(local["item_type"], "SIM Local")
		self.assertEqual(local["items"][0]["item"], "LOCAL")
		self.assertEqual((iot["item_type"], iot["total_qty"]), ("SIM IOT", 2))
		self.assertEqual([g["item_type"] for g in iot["groups"]], ["SIM IOT Camera", "SIM IOT GPS"])
		self.assertEqual(job["swap_items_groups"][0]["groups"][0]["items"], job["swap_items"])
		self.assertEqual(job["removal_items_groups"][0]["items"], job["removal_items"])
		self.assertEqual(job["replaced_items_groups"][0]["item_type"], "Safety")
		self.assertEqual(job["replaced_items_groups"][0]["items"][0]["new_asset"], "IM")
		self.assertEqual(job["replaced_items"][0]["old_asset_details"]["item_group"], "Safety")

	@patch("fleet.v2.task_v2.get_vehicle_details")
	def test_vehicle_uses_authorized_rows_only(self, details):
		details.return_value = {"status": "error", "code": "NOT_FOUND"}
		self.assertEqual(api.get_vehicle_details("CAR", "TASK", "Removal"), details.return_value)
		self.lookup.assert_not_called()
		details.return_value = {
			"status": "success",
			"installed_items": [
				{"item_type": "Legacy", "items": [{"item_code": "PB", "serial_no": "PB_00001"}]}
			],
		}
		(group,) = api.get_vehicle_details("CAR", "TASK", "Removal")["installed_items"]
		self.assertEqual(group["item_type"], "Safety")
		self.assertTrue(group["items"][0]["technician_return_only"])
		self.assertEqual(self.lookup.call_args.kwargs["filters"], {"name": ["in", ["PB"]]})

	@patch.object(api, "_get_auth", return_value=("Employee", None))
	@patch.object(api, "_get_tech_warehouse", return_value="Tech")
	@patch("frappe.get_list", return_value=["Safety", "SIM", "Empty"])
	@patch.object(api, "warehouse_serials", return_value={"PB": ["PB_00001"]})
	def test_card_totals_and_serial_policy_use_different_fields(self, serials, *_):
		self.lookup.return_value = []
		db = Mock()
		db.sql.side_effect = [
			[frappe._dict(item_group="Safety", qty=3)],
			[
				frappe._dict(
					item_type="Safety",
					custom_item_type="Panic Button",
					item_code="PB",
					qty=3,
					icon=None,
					item_name="Button",
					brand=None,
				)
			],
		]
		with patch("frappe.db", db):
			cards = api.card_view()["cards"]
			(group,) = api.get_select_items()["groups"]
		self.assertEqual([c["item_group"] for c in cards], ["Safety", "SIM Local", "SIM IOT", "Empty"])
		self.assertEqual([c["qty"] for c in cards], [3, 0, 0, 0])
		serials.assert_called_once_with("Tech", [{"item_code": "PB", "item_type": "Panic Button"}])
		self.assertEqual(group["items"][0]["serial_nos"], ["PB_00001"])
		self.assertEqual(group["total_qty"], 3)
