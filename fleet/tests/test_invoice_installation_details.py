import json

import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.invoice_installation_details import ensure_installation_details


class TestInvoiceInstallationDetails(IntegrationTestCase):
    def invoice(self):
        return frappe.get_doc({"doctype": "Sales Invoice", "posting_date": "2026-12-28",
            "custom_billing_start_date": "2026-08-01", "custom_fleet_data_json": '[{"keep":"local"}]',
            "custom_cb_fleet_data_json": '[{"keep":"cb"}]', "items": [
                {"item_code": "DISPLAY-GPS", "custom_vehicle": "DISPLAY-CAR",
                 "custom_registration_number": "DISPLAY-CAR", "custom_is_installation": 1,
                 "custom_billing_decision": "Chargeable", "rate": 250, "custom_original_rate": 250},
                {"item_code": "DISPLAY-GPS", "custom_is_subscription": 1, "rate": 500},
            ]})

    def test_missing_installation_table_uses_items_without_overwriting_fleet_tables(self):
        doc = self.invoice()
        ensure_installation_details(doc)
        rows = json.loads(doc.custom_installation_data_json)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "DISPLAY-GPS")
        self.assertEqual(rows[0]["rate"], 250)
        self.assertEqual(doc.custom_fleet_data_json, '[{"keep":"local"}]')
        self.assertEqual(doc.custom_cb_fleet_data_json, '[{"keep":"cb"}]')
        self.assertEqual(doc.items[1].rate, 500)

    def test_existing_installation_table_is_preserved(self):
        doc = self.invoice()
        doc.custom_installation_data_json = '[{"code":"existing","rate":123}]'
        ensure_installation_details(doc)
        self.assertEqual(doc.custom_installation_data_json, '[{"code":"existing","rate":123}]')

    def test_installation_date_prefers_actual_installation_date(self):
        key = "INST-DISPLAY-" + frappe.generate_hash(length=8)
        frappe.get_doc({"doctype": "Vehicle", "name": key, "license_plate": key}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": key, "parenttype": "Vehicle",
            "parentfield": "custom_vehicle_item", "item": "DISPLAY-GPS", "status": "Installed",
            "date_of_installation": "2026-07-12", "date": "2026-07-20"}).db_insert()
        doc = self.invoice()
        doc.items[0].custom_vehicle = key
        doc.custom_fleet_data_json = json.dumps([
            {"vehicle_no": key, "device_number": "DISPLAY-GPS", "sep_26_rate": 250},
            {"vehicle_no": key, "device_number": "DISPLAY-GPS", "date_of_installation": "2026-01-01"},
        ])
        ensure_installation_details(doc)
        self.assertEqual(json.loads(doc.custom_installation_data_json)[0]["installation_date"], "2026-07-12")
        rows = json.loads(doc.custom_fleet_data_json)
        self.assertEqual(rows[0]["date_of_installation"], "2026-07-12")
        self.assertEqual(rows[0]["sep_26_rate"], 250)
        self.assertEqual(rows[1]["date_of_installation"], "2026-01-01")
