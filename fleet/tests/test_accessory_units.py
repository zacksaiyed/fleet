import unittest
from unittest.mock import Mock, patch

import frappe

from fleet.custom_py import accessory_units as units


class TestAccessoryUnits(unittest.TestCase):
	def setUp(self):
		self.db = Mock()
		for mock in (
			patch("frappe.db", self.db),
			patch("frappe._", lambda text: text),
			patch("fleet.custom_py.accessory_units._", lambda text: text),
			patch("frappe.throw", side_effect=frappe.ValidationError),
		):
			mock.start()
			self.addCleanup(mock.stop)

	def test_numbering_and_bulk_selection(self):
		for kind, series, number in [
			("Panic Button", "PB_.#####", "PB_00001"),
			("Immobilizer", "IM-.###", "IM-001"),
		]:
			doc = frappe._dict(custom_item_type=kind, is_new=lambda: True)
			units.configure_item(doc)
			self.assertEqual((doc.is_stock_item, doc.has_serial_no, doc.serial_no_series), (1, 1, series))
			units.validate_numbers(kind, [number])
			for numbers in ([number, number], [""], ["PB_1"], ["IM-01"], ["Z-001"]):
				with self.assertRaises(frappe.ValidationError):
					units.validate_numbers(kind, numbers)
		units.validate_numbers("Immobilizer", ["IM-1000"])

	def test_transfer_and_identity(self):
		a, b = [frappe._dict(item="PB", serial_no=n) for n in ("PB_00001", "PB_00002")]
		self.assertNotEqual(units.unit_key(a), units.unit_key(b))
		self.assertEqual(units.stock_fields(a), {"serial_no": a.serial_no, "use_serial_batch_fields": 1})
		self.assertEqual(units.stock_fields(frappe._dict(item="GPS")), {})

	def test_wrong_custody(self):
		row = frappe._dict(item="PB", serial_no="PB_00001")
		stock = frappe._dict(item_code="PB", warehouse="Tech", company="Company", status="Active")
		self.db.get_value.return_value = stock
		units.check_stock(row, "Tech", "Company")
		self.assertTrue(self.db.get_value.call_args.kwargs["for_update"])
		for field in stock:
			self.db.get_value.return_value = frappe._dict({**stock, field: "Other"})
			with self.assertRaises(frappe.ValidationError):
				units.check_stock(row, "Tech", "Company")

	def test_duplicate_or_missing_serial_and_disguised_sku(self):
		row = frappe._dict(item="PB", serial_no="PB_00001", item_type="GPS Device")
		with patch("frappe.get_cached_value", return_value="Panic Button"):
			self.assertEqual(units._selected([row]), {row.serial_no: row})
			self.assertEqual(row.item_type, "Panic Button")
			with self.assertRaises(frappe.ValidationError):
				units._selected([row, row])
			with self.assertRaises(frappe.ValidationError):
				units._selected([frappe._dict(item="PB")])
		with (
			patch("frappe.get_cached_value", return_value="GPS Device"),
			self.assertRaises(frappe.ValidationError),
		):
			units._selected([row])

	def test_reservation_conflict_and_denied_serial(self):
		self.db.sql.side_effect = [[], [], [("pending",)]]
		with self.assertRaises(frappe.ValidationError):
			units._check_reservation("PB_00001", job="J")
		with (
			patch("frappe.has_permission", side_effect=[True, False]),
			self.assertRaises(frappe.ValidationError),
		):
			units._check_access(["WH"], ["PB_00001"])

	def test_vehicle_preserves_siblings_and_partial_return(self):
		from types import SimpleNamespace

		from fleet.erpnext_events.vehicle import _remove_duplicate_vehicle_items
		from fleet.fleet.doctype.job.job import Job

		vehicle = Mock()
		vehicle.flags = frappe._dict()
		rows = []
		vehicle.get.side_effect = lambda *args: rows
		vehicle.append.side_effect = lambda key, data: rows.append(frappe._dict(data))
		job = SimpleNamespace(
			item_installed_removed=[
				frappe._dict(
					item="PB", item_type="Panic Button", serial_no=n, installed_or_removed="Installed"
				)
				for n in ("PB_00001", "PB_00002")
			],
			flags=frappe._dict(),
			vehicle_number="CAR",
			name="J",
			task_type="Accessory",
			date="2026-12-01",
			chargeable_reason=None,
			chargeable_reason_description=None,
			_attach_job_images_to_vehicle=Mock(),
		)
		job._set_chargeable_on_matched_vehicle_items = lambda v: Job._set_chargeable_on_matched_vehicle_items(
			job, v
		)
		with patch("frappe.get_doc", return_value=vehicle):
			Job._handle_accessory_vehicle(job)
			_remove_duplicate_vehicle_items(vehicle)
			vehicle.set.assert_not_called()
			self.assertEqual(
				[(r.serial_no, r.installation_job) for r in rows], [("PB_00001", "J"), ("PB_00002", "J")]
			)
			job.item_installed_removed = job.item_installed_removed[:1]
			job.item_installed_removed[0].installed_or_removed = "Removed"
			job.task_type = "Removal"
			Job._handle_removal_vehicle(job)
			self.assertEqual([r.status for r in rows], ["Removed", "Installed"])
			self.assertEqual([r.is_chargeable for r in rows], [1, 1])
			self.db.set_value.assert_not_called()

	def test_per_unit_collection_and_retry(self):
		from datetime import date

		from fleet.custom_py import billing

		rows = [
			frappe._dict(
				item=code,
				item_type=kind,
				serial_no=number,
				installation_job="JOB",
				status=status,
				is_chargeable=1,
				date_of_installation="2026-01-12",
			)
			for code, kind, number, status in [
				("PB", "Panic Button", "PB_00001", "Removed"),
				("PB", "Panic Button", "PB_00002", "Installed"),
				("IM", "Immobilizer", "IM-001", "Installed"),
			]
		]
		vehicle = frappe._dict(name="CAR", custom_customer="C", custom_vehicle_item=rows)
		customer = frappe._dict(name="C")
		months = [{"year": 2026, "month": m, "label": str(m)} for m in (1, 2)]
		self.db.get_value.return_value = None
		self.db.sql.return_value = []

		def collect():
			items = billing._collect_all_billing_items(
				[vehicle],
				{"CAR": vehicle},
				{"C": customer},
				customer,
				None,
				months,
				date(2026, 1, 1),
				date(2026, 2, 28),
				False,
				False,
				False,
				1,
			)
			return [x["invoice_item"] for x in items]

		with (
			patch.object(billing, "_", lambda s: s),
			patch.object(billing, "get_customer_billing_currency", return_value="USD"),
			patch.object(billing, "get_annual_advance_coverage", return_value=[]),
			patch.object(billing, "get_vehicle_classification", return_value="LOCAL"),
			patch.object(billing, "_collect_month_candidate_items", return_value={}),
			patch.object(
				billing, "_resolve_installation_rate", side_effect=lambda *a, **kw: 25 if a[3] == "IM" else 10
			),
			patch.object(
				billing.accessory_billing, "service_for", side_effect=lambda kind: kind + " Service"
			),
			patch("frappe.get_cached_value", return_value="Services"),
		):
			lines = collect()
			self.assertEqual(
				[x["custom_accessory_serial_no"] for x in lines], ["PB_00001", "PB_00002", "IM-001"]
			)
			self.assertEqual(sum(x["custom_final_rate"] for x in lines), 45)
			self.assertTrue(
				all(
					x["qty"] == 1
					and x["custom_is_installation"]
					and not x["custom_is_subscription"]
					and x["item_code"].endswith(" Service")
					for x in lines
				)
			)
			self.db.sql.return_value = [("JOB", r.serial_no) for r in rows]
			self.assertEqual(collect(), [])
			self.db.sql.return_value.pop()
			self.assertEqual([x["custom_accessory_serial_no"] for x in collect()], ["IM-001"])

	def test_invoice_guards(self):
		from fleet.custom_py import accessory_billing as billing

		line = frappe._dict(
			item_code="SERVICE",
			custom_vehicle="CAR",
			qty=1,
			rate=5,
			custom_is_installation=1,
			custom_source_job="J",
			custom_accessory_serial_no="IM-001",
		)
		doc = frappe._dict(name="DRAFT", customer="C", items=[line])
		self.db.get_value.return_value = frappe._dict(
			item_type="Immobilizer", customer="C", status="Completed"
		)
		self.db.sql.return_value = []
		with (
			patch.object(billing, "_", lambda s: s),
			patch.object(billing, "service_for", return_value="SERVICE"),
			patch("frappe.get_cached_value", return_value="Services"),
		):
			billing.validate_invoice(doc)
			self.assertTrue(self.db.get_value.call_args.kwargs["for_update"])
			for change in [
				{"update_stock": 1},
				{"items": [line, line]},
				{"items": [frappe._dict({**line, "qty": 2})]},
			]:
				with self.assertRaises(frappe.ValidationError):
					billing.validate_invoice(frappe._dict({**doc, **change}))
			self.db.sql.return_value = [("other",)]
			with self.assertRaises(frappe.ValidationError):
				billing.validate_invoice(doc)

	def test_return_workflow_is_limited_to_matching_serial_removals(self):
		import json
		from pathlib import Path

		workflows = json.loads((Path(__file__).parents[1] / "fixtures/workflow.json").read_text())
		workflow = next(w for w in workflows if w["document_type"] == "Material Transfer")
		transitions = [
			t
			for t in workflow["transitions"]
			if t["allowed"] == "Support Team" and "Customer to Technician" in t["condition"]
		]
		self.assertEqual([t["action"] for t in transitions], ["Transfer Material", "Approve"])
		doc = frappe._dict(
			name="MT", purpose="Customer to Technician", source="Client", target="Tech", job="J"
		)
		job = {
			"name": "J",
			"task_type": "Removal",
			"status": "Completed",
			"customer_warehouse": "Client",
			"technician_warehouse": "Tech",
		}

		def lookup(doctype, filters, field):
			if doctype == "Job":
				return filters == job
			return filters == {"parent": "MT", "serial_no": ["is", "set"]}

		for transition in transitions:
			for changes, expected in [
				({}, True),
				({"target": "Other"}, False),
				({"job": "Wrong"}, False),
				({"name": "No Serial"}, False),
			]:
				globals_ = {"frappe": frappe._dict(db=frappe._dict(get_value=lookup))}
				self.assertEqual(
					frappe.safe_eval(
						transition["condition"], globals_, {"doc": frappe._dict({**doc, **changes})}
					),
					expected,
				)

	def test_same_model_replacement_requires_the_correct_removed_unit(self):
		old = frappe._dict(item="PB", serial_no="PB_00001", installed_or_removed="Removed")
		new = frappe._dict(
			item="PB", serial_no="PB_00002", installed_or_removed="Installed", replace_against="PB"
		)
		job = frappe._dict(item_installed_removed=[old, new])
		with patch("frappe.get_cached_value", return_value="Panic Button"):
			selected = units._selected(job.item_installed_removed)
			units._match_replacements(job, selected)
			self.assertEqual(new.replace_against_serial_no, old.serial_no)
			new.replace_against_serial_no = "PB_00003"
			with self.assertRaises(frappe.ValidationError):
				units._match_replacements(job, selected)

	def test_no_subscription_even_with_an_incorrect_setting(self):
		from fleet.custom_py.item_type_billing import is_type_charge_enabled

		for kind in units.SERIES:
			self.assertFalse(is_type_charge_enabled(kind, "subscription"))

	def test_rejects_units_on_another_vehicle_or_with_a_different_technician(self):
		row = frappe._dict(item="PB", serial_no="PB_00001", installed_or_removed="Removed")
		job = frappe._dict(
			name="J",
			customer="C",
			assigned_technician="T",
			technician_warehouse="TW",
			customer_warehouse="CW",
			vehicle_number="CAR",
			item_installed_removed=[row],
			task_type="Removal",
			status="In Review",
			get_doc_before_save=lambda: None,
		)
		self.db.get_single_value.return_value = "Stock Company"
		self.db.get_value.return_value = "C"
		self.db.sql.return_value = []
		with (
			patch("frappe.get_cached_value", return_value="Panic Button"),
			patch("frappe.has_permission", return_value=True),
			patch("fleet.custom_py.permissions.job_has_permission", return_value=True) as allowed,
			patch.object(units, "check_stock") as check,
			patch.object(units, "_installed_on", return_value="CAR") as installed,
		):
			units.validate_job(job)
			check.assert_called_once_with(row, "CW", "Stock Company")
			installed.return_value = "OTHER"
			with self.assertRaises(frappe.ValidationError):
				units.validate_job(job)
			allowed.return_value = False
			with self.assertRaises(frappe.ValidationError):
				units.validate_job(job)

	def test_native_upload_examples_and_number_series(self):
		import csv
		from datetime import datetime
		from pathlib import Path

		from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import (
			parse_csv_file_to_get_serial_batch,
		)
		from frappe.model import naming

		examples = Path(__file__).parents[2] / "docs/engineering/examples"
		for kind, filename in (
			("Panic Button", "accessory-serials-demo.csv"),
			("Immobilizer", "immobilizer-serials-demo.csv"),
		):
			with (examples / filename).open(newline="") as file:
				serials, batches = parse_csv_file_to_get_serial_batch(csv.reader(file))
			self.assertFalse(batches)
			self.assertEqual(len(serials), 100)
			self.assertTrue(all(r["qty"] == 1 for r in serials))
			numbers = [r["serial_no"] for r in serials]
			units.validate_numbers(kind, numbers)
			series = units.SERIES[kind]
			naming.NamingSeries(series).validate()
			with (
				patch.object(naming, "has_custom_parser", return_value=None),
				patch.object(naming, "now_datetime", return_value=datetime(2026, 12, 1)),
			):
				for count, label in enumerate(numbers, 1):
					generated = naming.parse_naming_series(
						series, number_generator=lambda prefix, width: str(count).zfill(width)
					)
					self.assertEqual(label, generated)
