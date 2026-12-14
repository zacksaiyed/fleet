import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.erpnext_events.vehicle_rename import _replace_vehicle_references


class TestVehicleRename(FrappeTestCase):
    def setUp(self):
        self.previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, self.previous_user)
        self.addCleanup(frappe.db.rollback)

    def make_vehicle(self):
        name = "TESTRENAME" + frappe.generate_hash(length=8).upper()
        doc = frappe.get_doc({"doctype": "Vehicle", "name": name, "license_plate": name})
        doc.db_insert()
        return doc

    def test_rename_updates_job_and_plate(self):
        vehicle = self.make_vehicle()
        new_name = vehicle.name + "NEW"
        job = frappe.get_doc({
            "doctype": "Job", "name": "TEST-RENAME-" + frappe.generate_hash(length=8),
            "vehicle_number": vehicle.name, "new_vehicle_number": vehicle.name,
        })
        job.db_insert()
        frappe.rename_doc("Vehicle", vehicle.name, new_name)
        self.assertEqual(frappe.db.get_value("Vehicle", new_name, "license_plate"), new_name)
        self.assertEqual(frappe.db.get_value("Job", job.name, "vehicle_number"), new_name)
        self.assertEqual(frappe.db.get_value("Job", job.name, "new_vehicle_number"), new_name)

    def test_merge_refuses_source_items(self):
        source, target = self.make_vehicle(), self.make_vehicle()
        row = frappe.get_doc({
            "doctype": "Vehicle Item", "parent": source.name, "parenttype": "Vehicle",
            "parentfield": "custom_vehicle_item", "item": "TEST-ITEM", "status": "Installed",
        })
        row.db_insert()
        with self.assertRaises(frappe.ValidationError):
            frappe.rename_doc("Vehicle", source.name, target.name, merge=True)
        self.assertTrue(frappe.db.exists("Vehicle", source.name))
        self.assertTrue(frappe.db.exists("Vehicle Item", row.name))

    def test_merge_without_items_updates_references(self):
        source, target = self.make_vehicle(), self.make_vehicle()
        job = frappe.get_doc({
            "doctype": "Job", "name": "TEST-RENAME-" + frappe.generate_hash(length=8),
            "vehicle_number": source.name,
        })
        job.db_insert()
        frappe.rename_doc("Vehicle", source.name, target.name, merge=True)
        self.assertEqual(frappe.db.get_value("Job", job.name, "vehicle_number"), target.name)

    def test_json_only_replaces_vehicle_keys_with_exact_match(self):
        data = [{"vehicle_no": "OLD", "registration_number": "OLD", "description": "OLD",
                 "nested": {"license_plate": "OLD"}, "other": {"vehicle_no": "OLD2"}, "rate": 100}]
        result = _replace_vehicle_references(data, "OLD", "NEW")
        self.assertEqual(result[0]["vehicle_no"], "NEW")
        self.assertEqual(result[0]["nested"]["license_plate"], "NEW")
        self.assertEqual(result[0]["description"], "OLD")
        self.assertEqual(result[0]["other"]["vehicle_no"], "OLD2")
        self.assertEqual(result[0]["rate"], 100)
