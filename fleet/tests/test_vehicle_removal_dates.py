import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, nowdate

from fleet.erpnext_events.vehicle import _sync_vehicle_item_dates


class TestVehicleRemovalDates(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.vehicle = frappe.get_doc({
            "doctype": "Vehicle", "name": "REMOVAL-" + frappe.generate_hash(length=8),
        })
        self.vehicle.db_insert()
        self.row = self.vehicle.append("custom_vehicle_item", {
            "item": "REMOVAL-SIM", "status": "Installed",
            "date": "2026-01-01", "date_of_installation": "2026-01-01",
        })
        self.row.db_insert()
        self.row = frappe.get_doc("Vehicle Item", self.row.name)
        self.row._doc_before_save = frappe.get_doc("Vehicle Item", self.row.name)
        self.row.status = "Removed"

    def test_removal_does_not_reuse_installation_date(self):
        _sync_vehicle_item_dates(self.row)
        self.assertEqual(getdate(self.row.date_of_removal), getdate(nowdate()))
        self.assertEqual(getdate(self.row.date_of_installation), getdate("2026-01-01"))

    def test_explicit_removal_date_is_preserved(self):
        self.row.date_of_removal = "2026-02-15"
        _sync_vehicle_item_dates(self.row)
        self.assertEqual(getdate(self.row.date_of_removal), getdate("2026-02-15"))

    def test_changed_legacy_date_is_used_as_removal_date(self):
        self.row.date = "2026-02-15"
        _sync_vehicle_item_dates(self.row)
        self.assertEqual(getdate(self.row.date_of_removal), getdate("2026-02-15"))

    def test_new_removed_row_does_not_reuse_installation_date(self):
        row = frappe.get_doc({
            "doctype": "Vehicle Item", "status": "Removed",
            "date": "2026-01-01", "date_of_installation": "2026-01-01",
        })
        _sync_vehicle_item_dates(row)
        self.assertEqual(getdate(row.date_of_removal), getdate(nowdate()))
