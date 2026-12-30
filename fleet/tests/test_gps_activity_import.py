import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.gps_activity_import import get_imported_gps_activities, resolve_activity_sim


class TestGpsActivityImport(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.set_value("Item Group", "GPS Device", "custom_is_subscription", 1)
        key = "GPS-IMPORT-" + frappe.generate_hash(length=8).upper()
        self.customer = key + "-CUSTOMER"
        self.vehicle = key + "-VEHICLE"
        self.gps = key + "-GPS"
        self.sim = key + "-SIM"
        frappe.get_doc({"doctype": "Customer", "name": self.customer,
                        "customer_name": self.customer}).db_insert()
        frappe.get_doc({"doctype": "Vehicle", "name": self.vehicle,
                        "custom_customer": self.customer}).db_insert()
        for item, kind in ((self.gps, "GPS Device"), (self.sim, "SIM")):
            frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                            "item_name": item, "custom_item_type": kind,
                            "custom_sim_type": "Local" if kind == "SIM" else None}).db_insert()
            frappe.get_doc({"doctype": "Vehicle Item", "parent": self.vehicle,
                "parenttype": "Vehicle", "parentfield": "custom_vehicle_item", "item": item,
                "status": "Installed", "date_of_installation": "2026-08-01"}).db_insert()

    def test_gps_excel_header_and_row_map_to_sim_signal(self):
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        headers = ["vehicle", "gps item", "last activity date"]
        mapping, missing = importer._get_field_map(headers)
        self.assertFalse(missing)
        result = importer._validate_activity_row(dict(zip(headers, [
            self.vehicle, self.gps, "2026-08-15"])), mapping, 2)
        self.assertFalse(result.get("error"), result)
        self.assertEqual(result["activity"]["item"], self.sim)
        self.assertEqual(result["activity"]["gps_item"], self.gps)

    def test_gps_import_updates_activity_details_and_classification_log(self):
        from datetime import date

        importer = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        importer.db_insert()
        activity = {"customer": self.customer, "vehicle": self.vehicle, "item": self.sim,
                    "gps_item": self.gps, "last_activity_date": "2026-08-15"}
        from fleet.custom_py.device_classification_logs import sync_device_logs

        sync_device_logs(self.vehicle, "2026-08-01")
        history_count = frappe.db.count("Vehicle Classification History", {"vehicle": self.vehicle})
        for day in ("2026-08-15", "2026-08-21"):
            activity["last_activity_date"] = day
            importer.flags.parsed_activities = [activity]
            importer.flags.sync_activity_detail_docs = True
            importer._sync_activity_detail_docs()
        details = frappe.get_all("Vehicle Activity Details", filters={"vehicle_activity": importer.name},
            fields=["name", "item", "gps_item", "classification"])
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0].gps_item, self.gps)
        self.assertEqual(details[0].item, self.sim)
        self.assertEqual(details[0].classification, "Local")
        log = frappe.db.get_value("Vehicle Classification Log", {"vehicle": self.vehicle},
            ["classification_type", "local_last_activity_date"], as_dict=True)
        self.assertEqual(log.classification_type, "Local")
        self.assertEqual(log.local_last_activity_date, date(2026, 8, 21))
        self.assertEqual(frappe.db.count("Vehicle Classification History", {"vehicle": self.vehicle}), history_count)
        frappe.delete_doc("Vehicle Activity Details", details[0].name)
        self.assertIsNone(frappe.db.get_value("Vehicle Classification Log",
            {"vehicle": self.vehicle}, "local_last_activity_date"))

    def test_missing_sim_is_an_error(self):
        frappe.db.delete("Vehicle Item", {"parent": self.vehicle, "item": self.sim})
        with self.assertRaisesRegex(frappe.ValidationError, "exactly one SIM"):
            resolve_activity_sim(self.vehicle, self.gps, "2026-08-15")

    def test_reupload_skips_saved_activity_and_does_not_touch_log(self):
        activity = {"customer": self.customer, "vehicle": self.vehicle, "item": self.sim,
                    "gps_item": self.gps, "last_activity_date": "2026-08-15"}
        first = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        first.db_insert()
        first.flags.parsed_activities = [activity, activity]
        first.flags.sync_activity_detail_docs = True
        first._sync_activity_detail_docs()
        filters = {"vehicle": self.vehicle}
        self.assertEqual(frappe.db.count("Vehicle Activity Details", filters), 1)
        detail = frappe.db.get_value("Vehicle Activity Details", filters, ["name", "modified"], as_dict=True)
        log = frappe.db.get_value("Vehicle Classification Log", filters, ["name", "modified"], as_dict=True)
        for importer in (first, frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})):
            if importer.is_new():
                importer.db_insert()
            importer.flags.parsed_activities = [activity]
            importer.flags.sync_activity_detail_docs = True
            importer._sync_activity_detail_docs()
        self.assertEqual(frappe.db.count("Vehicle Activity Details", filters), 1)
        self.assertEqual(frappe.db.get_value("Vehicle Activity Details", detail.name, "modified"), detail.modified)
        self.assertEqual(frappe.db.get_value("Vehicle Classification Log", log.name, "modified"), log.modified)

    def test_gps_upload_recognizes_existing_legacy_sim_activity(self):
        from fleet.custom_py.gps_activity_import import find_saved_activity

        detail = frappe.get_doc({"doctype": "Vehicle Activity Details", "vehicle": self.vehicle,
            "customer": self.customer, "item": self.sim, "last_activity_date": "2026-08-15"})
        detail.insert(ignore_permissions=True)
        row = {"vehicle": self.vehicle, "customer": self.customer, "item": self.sim,
               "gps_item": self.gps, "last_activity_date": "2026-08-15"}
        self.assertEqual(find_saved_activity(row), detail.name)
        row["last_activity_date"] = "2026-08-16"
        self.assertFalse(find_saved_activity(row))

    def test_multiple_sim_signals_are_an_error(self):
        other = self.sim + "-OTHER"
        frappe.get_doc({"doctype": "Item", "name": other, "item_code": other,
                        "item_name": other, "custom_item_type": "SIM", "custom_sim_type": "Local"}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": self.vehicle,
            "parenttype": "Vehicle", "parentfield": "custom_vehicle_item", "item": other,
            "status": "Installed", "date_of_installation": "2026-08-01"}).db_insert()
        with self.assertRaisesRegex(frappe.ValidationError, "exactly one SIM"):
            resolve_activity_sim(self.vehicle, self.gps, "2026-08-15")

    def test_existing_sim_import_displays_gps_item(self):
        name = self.vehicle + "-IMPORT"
        frappe.get_doc({"doctype": "Vehicle Activities", "name": name,
                        "customer": self.customer}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Activity Details", "vehicle_activity": name,
            "vehicle": self.vehicle, "customer": self.customer, "item": self.sim,
            "last_activity_date": "2026-08-15", "classification": "Local"}).db_insert()
        rows = get_imported_gps_activities(name)
        self.assertEqual(rows[0]["gps_item"], self.gps)

    def test_missing_manual_activity_date_remains_error(self):
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        result = importer._validate_activity_row({"vehicle": self.vehicle,
            "gps item": self.gps, "last activity date": ""},
            {"vehicle": 0, "item": 1, "last_activity_date": 2}, 2)
        self.assertIn("last_activity_date", result["error"])
