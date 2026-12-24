from datetime import date

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, nowdate

from fleet.erpnext_events.vehicle import _sync_vehicle_item_dates
from fleet.patches.backfill_missing_installation_dates import execute


class TestMissingInstallationDates(IntegrationTestCase):
    def setUp(self):
        self.key = "INSTALL-DATE-" + frappe.generate_hash(length=8)
        frappe.get_doc({"doctype": "Vehicle", "name": self.key, "license_plate": self.key}).db_insert()

    def make_row(self, **values):
        row = frappe.get_doc({
            "doctype": "Vehicle Item", "parent": self.key, "parenttype": "Vehicle",
            "parentfield": "custom_vehicle_item", "status": "Installed", **values,
        })
        row.db_insert()
        frappe.db.set_value("Vehicle Item", row.name, "creation", "2026-08-15 09:14:06")
        return frappe.get_doc("Vehicle Item", row.name)

    def test_backfill_uses_record_creation_and_is_idempotent(self):
        row = self.make_row()
        execute()
        execute()
        row.reload()
        self.assertEqual(getdate(row.date_of_installation), date(2026, 8, 15))
        self.assertEqual(getdate(row.date), date(2026, 8, 15))

    def test_existing_item_date_takes_precedence(self):
        row = self.make_row(date="2026-09-02")
        execute()
        row.reload()
        self.assertEqual(getdate(row.date_of_installation), date(2026, 9, 2))

    def test_known_installation_and_removal_dates_are_preserved(self):
        installed = self.make_row(date_of_installation="2026-07-20", date="2026-07-21")
        removed = self.make_row(status="Removed", date_of_removal="2026-09-01")
        execute()
        installed.reload()
        removed.reload()
        self.assertEqual(getdate(installed.date_of_installation), date(2026, 7, 20))
        self.assertEqual(getdate(installed.date), date(2026, 7, 21))
        self.assertFalse(removed.date_of_installation)
        self.assertEqual(getdate(removed.date_of_removal), date(2026, 9, 1))

    def test_existing_undated_item_uses_creation_on_save(self):
        row = self.make_row()
        _sync_vehicle_item_dates(row)
        self.assertEqual(getdate(row.date_of_installation), date(2026, 8, 15))

    def test_new_item_added_to_old_vehicle_uses_today(self):
        row = frappe.new_doc("Vehicle Item")
        row.status = "Installed"
        row.creation = "2026-08-15 09:14:06"
        _sync_vehicle_item_dates(row)
        self.assertEqual(getdate(row.date_of_installation), getdate(nowdate()))

    def test_explicit_installation_date_on_new_item_is_preserved(self):
        row = frappe.new_doc("Vehicle Item")
        row.status = "Installed"
        row.date_of_installation = "2026-07-20"
        _sync_vehicle_item_dates(row)
        self.assertEqual(getdate(row.date_of_installation), date(2026, 7, 20))
        self.assertEqual(getdate(row.date), date(2026, 7, 20))
