import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.erpnext_events.vehicle_jobs import get_vehicle_jobs


class TestVehicleJobs(FrappeTestCase):
    def test_returns_only_related_jobs_including_swap(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.db.rollback)
        vehicle = "TEST-SIDEBAR-" + frappe.generate_hash(length=8)
        frappe.get_doc({"doctype": "Vehicle", "name": vehicle, "license_plate": vehicle}).db_insert()
        expected = set()
        dates = {}
        for index, fields in enumerate([
            {"vehicle_number": vehicle},
            {"new_vehicle_number": vehicle},
            {"vehicle_number": vehicle, "new_vehicle_number": vehicle},
            {"vehicle_number": "UNRELATED"},
        ]):
            name = "TEST-JOB-" + frappe.generate_hash(length=8)
            frappe.get_doc({"doctype": "Job", "name": name, "status": "Pending", "date": f"2026-01-{index + 1:02d}", **fields}).db_insert()
            if vehicle in fields.values():
                expected.add(name)
                dates[name] = index
        jobs = get_vehicle_jobs(vehicle)
        self.assertEqual({row.name for row in jobs}, expected)
        self.assertEqual(len(jobs), 3)
        self.assertEqual([row.name for row in jobs], sorted(expected, key=lambda name: dates[name], reverse=True))
