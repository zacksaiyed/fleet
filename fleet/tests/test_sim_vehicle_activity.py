from datetime import date

import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.custom_py.billing import _collect_month_candidate_items, get_vehicle_classification, get_subscription_rate
from fleet.custom_py.classification_scheduler import compute_vehicle_monthly_classification
from fleet.custom_py.sim_activity import get_sim_activity_dates
from fleet.custom_py.billing import _subscription_activity_decision
from fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details import (
    get_vehicle_items,
    validate_sim_activity,
)


class TestSimVehicleActivity(FrappeTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.db.rollback)
        self.key = "TEST-SIM-ACTIVITY-" + frappe.generate_hash(length=8)
        self.customer = self.key + "-CUSTOMER"
        frappe.get_doc({"doctype": "Customer", "name": self.customer, "customer_name": self.customer}).db_insert()
        self.vehicle = self.key + "-VEHICLE"
        frappe.get_doc({"doctype": "Vehicle", "name": self.vehicle, "custom_customer": self.customer}).db_insert()
        self.sim = self.make_item("SIM", "IOT")
        self.gps = self.make_item("GPS Device")
        for item in (self.sim, self.gps):
            frappe.get_doc({
                "doctype": "Vehicle Item", "parent": self.vehicle, "parenttype": "Vehicle",
                "parentfield": "custom_vehicle_item", "item": item,
                "item_type": "SIM" if item == self.sim else "GPS Device", "status": "Installed",
                "date_of_installation": "2026-01-10", "date": "2026-01-10",
                "is_chargeable": int(item == self.gps),
            }).db_insert()

    def make_item(self, item_type, sim_type=None, suffix=""):
        name = self.key + "-" + item_type + suffix
        frappe.get_doc({"doctype": "Item", "name": name, "item_code": name,
                        "item_name": name, "custom_item_type": item_type,
                        "custom_sim_type": sim_type}).db_insert()
        return name

    def test_dropdown_only_returns_installed_sim(self):
        rows = get_vehicle_items("Item", "", "name", 0, 20, {"vehicle": self.vehicle, "customer": self.customer})
        self.assertEqual([row[0] for row in rows], [self.sim])

    def test_form_classifies_each_sim_independently_of_vehicle_log(self):
        detail = self.make_activity(self.sim)
        detail.validate()
        self.assertEqual(detail.classification, "CB")
        frappe.get_doc({
            "doctype": "Vehicle Classification Log", "vehicle": self.vehicle,
            "customer": self.customer, "month": "2026-01-01", "classification_type": "Local",
        }).db_insert()
        detail.validate()
        self.assertEqual(detail.classification, "CB")
        local_sim = self.add_local_sim()
        local_activity = self.make_activity(local_sim)
        local_activity.validate()
        self.assertEqual(local_activity.classification, "Local")
        with self.assertRaisesRegex(frappe.ValidationError, "SIM items"):
            self.make_activity(self.gps).validate()

    def test_activity_date_must_be_within_installation_period(self):
        validate_sim_activity(self.vehicle, self.sim, "2026-01-10")
        with self.assertRaisesRegex(frappe.ValidationError, "before installation"):
            validate_sim_activity(self.vehicle, self.sim, "2026-01-09")
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.sim},
                            {"status": "Removed", "date_of_removal": "2026-01-20"})
        validate_sim_activity(self.vehicle, self.sim, "2026-01-19")
        with self.assertRaisesRegex(frappe.ValidationError, "not installed"):
            validate_sim_activity(self.vehicle, self.sim, "2026-01-20")

    def test_import_accepts_sim_and_maps_gps_to_sim(self):
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        field_map = {"vehicle": "vehicle", "item": "item", "last_activity_date": "last activity date"}
        row = {"vehicle": self.vehicle, "item": self.sim, "last activity date": "2026-01-15"}
        result = importer._validate_activity_row(row, field_map, 2)
        self.assertFalse(result.get("error"), result)
        self.assertEqual(result["activity"]["item"], self.sim)
        row["item"] = self.gps
        result = importer._validate_activity_row(row, field_map, 2)
        self.assertFalse(result.get("error"), result)
        self.assertEqual(result["activity"]["item"], self.sim)

    def test_sim_activity_is_used_for_gps_subscription(self):
        self.make_activity(self.sim).insert(ignore_permissions=True)
        candidates = _collect_month_candidate_items(
            self.vehicle, frappe.get_doc("Vehicle", self.vehicle), self.customer,
            date(2026, 1, 1), date(2026, 1, 31), date(2026, 1, 1), False,
        )
        self.assertEqual(candidates[self.gps], date(2026, 1, 15))
        self.assertNotIn(self.sim, candidates)

    def test_majority_days_and_monthly_log_select_subscription_rate(self):
        for effective_date, classification in (("2026-06-01", "Local"), ("2026-06-15", "CB")):
            frappe.get_doc({
                "doctype": "Vehicle Classification History", "vehicle": self.vehicle,
                "customer": self.customer, "item": self.sim,
                "effective_date": effective_date, "vehicle_classification": classification,
            }).db_insert()
        self.assertEqual(compute_vehicle_monthly_classification(self.vehicle, "2026-06-30"), "CB")
        frappe.db.set_value("Customer", self.customer, {"custom_usd_0": 20, "custom_usd_1": 10})
        customer = frappe.get_doc("Customer", self.customer)
        self.assertEqual(get_subscription_rate(customer, "CB", "USD", "2026-06-01")[0], 20)
        frappe.get_doc({
            "doctype": "Vehicle Classification Log", "vehicle": self.vehicle,
            "customer": self.customer, "month": "2026-06-01", "classification_type": "Local",
        }).db_insert()
        classification = get_vehicle_classification(self.vehicle, "2026-06-30")
        self.assertEqual(classification, "LOCAL")
        self.assertEqual(get_subscription_rate(customer, classification, "USD", "2026-06-01")[0], 10)

    def test_separate_last_dates_and_future_activity_cover_missing_month(self):
        local_sim = self.add_local_sim()
        log = frappe.get_doc({
            "doctype": "Vehicle Classification Log", "vehicle": self.vehicle,
            "customer": self.customer, "month": "2026-01-12", "classification_type": "CB",
        }).insert(ignore_permissions=True)
        self.assertEqual(str(log.month), "2026-01-01")
        cb_activity = self.make_activity(self.sim)
        cb_activity.last_activity_date = "2026-01-12"
        cb_activity.insert(ignore_permissions=True)
        local_activity = self.make_activity(local_sim)
        local_activity.last_activity_date = "2026-02-20"
        local_activity.insert(ignore_permissions=True)
        log.reload()
        self.assertEqual(log.cb_last_activity_date, date(2026, 1, 12))
        self.assertEqual(log.local_last_activity_date, date(2026, 2, 20))
        dates = get_sim_activity_dates(self.vehicle, "2026-01-01", self.customer, include_future=True)
        customer = frappe._dict(custom_installation_cutoff_day=15, custom_active_satus_cutoff_day=15)
        self.assertTrue(_subscription_activity_decision(customer, "2025-12-01", "2026-01-01", dates["Local"])[0])
        self.assertFalse(_subscription_activity_decision(customer, "2025-12-01", "2026-01-01", dates["CB"])[0])
        cb_activity.last_activity_date = "2026-02-05"
        cb_activity.save(ignore_permissions=True)
        candidates = _collect_month_candidate_items(
            self.vehicle, frappe.get_doc("Vehicle", self.vehicle), self.customer,
            date(2026, 1, 1), date(2026, 1, 31), date(2026, 1, 1), False, "CB",
        )
        self.assertEqual(candidates[self.gps], date(2026, 2, 5))
        cb_activity.last_activity_date = "2026-03-02"
        cb_activity.save(ignore_permissions=True)
        self.assertEqual(get_sim_activity_dates(self.vehicle, "2026-01-01", include_future=True)["CB"], date(2026, 3, 2))
        frappe.delete_doc("Vehicle Activity Details", cb_activity.name, ignore_permissions=True)
        log.reload()
        self.assertIsNone(log.cb_last_activity_date)
        self.assertEqual(log.local_last_activity_date, date(2026, 2, 20))

    def test_cb_has_priority_when_both_sim_types_are_installed(self):
        self.add_local_sim()
        self.assertEqual(compute_vehicle_monthly_classification(self.vehicle, "2026-01-01"), "CB")

    def test_sim_replacement_counts_local_and_cb_days(self):
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.sim},
                            {"date_of_installation": "2026-06-15", "date": "2026-06-15"})
        local_sim = self.add_local_sim()
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": local_sim},
                            {"date_of_installation": "2026-06-01", "date_of_removal": "2026-06-15", "status": "Removed"})
        self.assertEqual(compute_vehicle_monthly_classification(self.vehicle, "2026-06-01"), "CB")
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.sim},
                            {"date_of_installation": "2026-06-17", "date": "2026-06-17"})
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": local_sim},
                            "date_of_removal", "2026-06-17")
        self.assertEqual(compute_vehicle_monthly_classification(self.vehicle, "2026-06-01"), "LOCAL")

    def test_single_customer_import_requires_customer(self):
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "is_bulk": 0})
        with self.assertRaises(frappe.ValidationError):
            importer.validate()
        importer.customer = self.customer
        importer.validate()
        self.assertEqual(importer.customer, self.customer)

    def test_bulk_import_accepts_multiple_customers_and_exported_item_headers(self):
        second_customer = self.key + "-SECOND-CUSTOMER"
        second_vehicle = self.key + "-SECOND-VEHICLE"
        second_sim = self.make_item("SIM", "Local", "-BULK")
        frappe.get_doc({"doctype": "Customer", "name": second_customer,
                        "customer_name": "Second Customer"}).db_insert()
        frappe.get_doc({"doctype": "Vehicle", "name": second_vehicle,
                        "custom_customer": second_customer}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": second_vehicle,
                        "parenttype": "Vehicle", "parentfield": "custom_vehicle_item",
                        "item": second_sim, "item_type": "SIM", "status": "Installed",
                        "date_of_installation": "2026-01-10"}).db_insert()
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "name": self.key + "-IMPORT",
                                   "is_bulk": 1, "customer": self.customer, "customer_name": "Stale customer"})
        importer.validate()
        self.assertIsNone(importer.customer)
        self.assertIsNone(importer.customer_name)
        importer.db_insert()
        headers = importer._normalize_headers(["Customer ID", "Customer Name", "Vehicle", "Item", "Last Activity Date"])
        field_map, missing = importer._get_field_map(headers)
        self.assertEqual(missing, [])
        parsed = []
        for customer, vehicle, sim in ((self.customer, self.vehicle, self.sim), (second_customer, second_vehicle, second_sim)):
            row = importer._row_to_dict(headers, [customer, "Display name only", vehicle, sim, "2026-01-20"])
            result = importer._validate_activity_row(row, field_map, len(parsed) + 2)
            self.assertFalse(result.get("error"), result)
            parsed.append(result["activity"])
        importer._add_missing_vehicles({self.vehicle, second_vehicle})
        self.assertEqual(importer.get("vehicle_activity_error_details"), [])
        importer.flags.parsed_activities = parsed
        importer.flags.sync_activity_detail_docs = True
        importer._sync_activity_detail_docs()
        imported = frappe.get_all("Vehicle Activity Details", filters={"vehicle_activity": importer.name},
                                  fields=["customer", "item", "classification"])
        self.assertEqual(len(imported), 2)
        self.assertEqual({row.customer for row in imported}, {self.customer, second_customer})
        self.assertEqual({row.classification for row in imported}, {"Local", "CB"})

    def add_local_sim(self):
        item = self.make_item("SIM", "Local", "-LOCAL")
        frappe.get_doc({
            "doctype": "Vehicle Item", "parent": self.vehicle, "parenttype": "Vehicle",
            "parentfield": "custom_vehicle_item", "item": item, "item_type": "SIM",
            "status": "Installed", "date_of_installation": "2026-01-10", "date": "2026-01-10",
        }).db_insert()
        return item

    def make_activity(self, item):
        return frappe.get_doc({"doctype": "Vehicle Activity Details", "customer": self.customer,
                               "vehicle": self.vehicle, "item": item, "last_activity_date": "2026-01-15"})

    def test_checkup_sim_replacement_refreshes_log_and_removal_last_date(self):
        from fleet.custom_py.sim_activity import get_sim_day_counts, sync_sim_classification_changes

        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.sim},
                            {"date_of_installation": "2026-06-01", "date": "2026-06-01"})
        before = frappe.get_doc("Vehicle", self.vehicle)
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.sim},
                            {"status": "Removed", "date_of_removal": "2026-06-14"})
        local_sim = self.add_local_sim()
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": local_sim},
                            {"date_of_installation": "2026-06-15", "date": "2026-06-15"})
        vehicle = frappe.get_doc("Vehicle", self.vehicle)
        vehicle._doc_before_save = before
        sync_sim_classification_changes(vehicle)
        self.assertEqual(get_sim_day_counts(self.vehicle, "2026-06-01"), {"CB": 14, "LOCAL": 16})
        name = frappe.db.get_value("Vehicle Classification Log",
                                   {"vehicle": self.vehicle, "month": "2026-06-01"}, "name")
        log = frappe.get_doc("Vehicle Classification Log", name)
        self.assertEqual(log.classification_type, "Local")
        self.assertEqual(log.cb_last_activity_date, date(2026, 6, 14))
        self.assertIsNone(log.local_last_activity_date)
        before = frappe.get_doc("Vehicle", self.vehicle)
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": local_sim},
                            {"status": "Removed", "date_of_removal": "2026-06-30"})
        vehicle = frappe.get_doc("Vehicle", self.vehicle)
        vehicle._doc_before_save = before
        sync_sim_classification_changes(vehicle)
        log.reload()
        self.assertEqual(log.local_last_activity_date, date(2026, 6, 30))
        self.assertEqual(log.cb_last_activity_date, date(2026, 6, 14))

        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.sim},
                            "date_of_removal", "2026-06-20")
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": local_sim},
                            {"date_of_installation": "2026-06-21", "date": "2026-06-21"})
        candidates = _collect_month_candidate_items(
            self.vehicle, frappe.get_doc("Vehicle", self.vehicle), self.customer,
            date(2026, 6, 1), date(2026, 6, 30), date(2026, 6, 1), False, "CB",
        )
        self.assertEqual(candidates[self.gps], date(2026, 6, 20))

    def test_customer_error_scope_is_applied_before_required_values(self):
        other = self.key + "-OTHER"
        frappe.get_doc({"doctype": "Customer", "name": other, "customer_name": other}).db_insert()
        vehicle = self.key + "-OTHER-VEHICLE"
        frappe.get_doc({"doctype": "Vehicle", "name": vehicle, "custom_customer": other}).db_insert()
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        headers = importer._normalize_headers(["Customer ID", "Vehicle", "Item", "Last Activity Date"])
        field_map, _ = importer._get_field_map(headers)
        foreign = importer._row_to_dict(headers, [other, vehicle, self.sim, ""])
        selected = importer._row_to_dict(headers, [self.customer, self.vehicle, self.sim, ""])
        self.assertEqual(importer._validate_activity_row(foreign, field_map, 2), {"skip": True})
        self.assertIn("last_activity_date", importer._validate_activity_row(selected, field_map, 3)["error"])
        importer.is_bulk = 1
        importer.customer = None
        self.assertIn("last_activity_date", importer._validate_activity_row(foreign, field_map, 2)["error"])

    def test_new_activity_creates_month_log_and_keeps_previous_month(self):
        old = self.make_activity(self.sim)
        old.last_activity_date = "2026-01-20"
        old.insert(ignore_permissions=True)
        new = self.make_activity(self.sim)
        new.last_activity_date = "2026-02-25"
        new.insert(ignore_permissions=True)
        logs = frappe.get_all("Vehicle Classification Log", filters={"vehicle": self.vehicle},
                              fields=["month", "cb_last_activity_date"])
        self.assertEqual({frappe.utils.getdate(row.month) for row in logs}, {date(2026, 1, 1), date(2026, 2, 1)})
        self.assertTrue(all(frappe.utils.getdate(row.cb_last_activity_date) == date(2026, 2, 25) for row in logs))
