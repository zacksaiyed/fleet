from io import BytesIO

import frappe
from frappe.tests.utils import FrappeTestCase
from openpyxl import load_workbook

from fleet.api.vehicle_billing_report import download_report, get_report


class TestVehicleBillingReport(FrappeTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.db.rollback)
        self.key = "BULK-" + frappe.generate_hash(length=10)
        self.customer = self.key + "-CUSTOMER"
        frappe.get_doc({"doctype": "Customer", "name": self.customer, "customer_name": "Bulk Customer"}).db_insert()
        self.vehicle = self.key + "-VEHICLE"
        frappe.get_doc({"doctype": "Vehicle", "name": self.vehicle, "license_plate": self.vehicle, "custom_customer": self.customer}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": self.vehicle, "parenttype": "Vehicle", "parentfield": "custom_vehicle_item", "item_type": "SIM", "item": self.key + "-SIM", "status": "Installed", "date_of_installation": "2026-01-01"}).db_insert()

        frappe.get_doc({"doctype": "Item", "name": self.key + "-SIM", "item_code": self.key + "-SIM",
                        "item_name": "Test SIM", "custom_item_type": "SIM", "custom_sim_type": "Local"}).db_insert()

    def invoice(self, suffix, docstatus, outstanding):
        name = self.key + suffix
        frappe.get_doc({"doctype": "Sales Invoice", "name": name, "customer": self.customer, "posting_date": "2026-01-15", "docstatus": docstatus, "currency": "ZMW", "grand_total": 100, "outstanding_amount": outstanding}).db_insert()
        frappe.get_doc({"doctype": "Sales Invoice Item", "parent": name, "parenttype": "Sales Invoice", "parentfield": "items", "item_code": "GPS-TEST", "custom_vehicle": self.vehicle, "custom_is_subscription": 1, "custom_billing_month_label": "January 2026", "amount": 100, "custom_vehicle_type": "CB"}).db_insert()
        return name

    def test_actual_submitted_charges_and_invoice_payment_status(self):
        paid = self.invoice("-PAID", 1, 0)
        partial = self.invoice("-PARTIAL", 1, 25)
        unpaid = self.invoice("-UNPAID", 1, 100)
        self.invoice("-DRAFT", 0, 100)
        self.invoice("-CANCELLED", 2, 100)
        report = get_report("2026-01-01", "2026-01-31")
        rows = {row[5]: row for row in report["billing"] if row[0] == self.customer}
        self.assertEqual(set(rows), {paid, partial, unpaid})
        self.assertEqual(rows[paid][9], "Paid")
        self.assertEqual(rows[partial][9], "Partly Paid")
        self.assertEqual(rows[unpaid][9], "Unpaid")
        self.assertEqual(rows[partial][8], 100)
        self.assertEqual(rows[partial][11], 25)
        self.assertTrue(any(row[0] == self.customer and row[2] == self.vehicle and row[3] == self.key + "-SIM" for row in report["vehicles"]))

    def test_workbook_contains_both_sheets_and_safe_customer_text(self):
        self.invoice("-PAID", 1, 0)
        frappe.db.set_value("Customer", self.customer, "customer_name", "=dangerous")
        download_report("2026-01-01", "2026-01-31")
        book = load_workbook(BytesIO(frappe.response.filecontent))
        self.assertEqual(book.sheetnames, ["Vehicles and SIM", "Monthly Subscription"])
        headers = next(book["Vehicles and SIM"].values)
        self.assertEqual(headers[3], "Item")
        self.assertNotIn("Local Last Activity Date", headers)
        self.assertNotIn("CB Last Activity Date", headers)
        rows = list(book["Monthly Subscription"].values)
        row = next(row for row in rows[1:] if row[0] == self.customer)
        self.assertEqual(row[1], "'=dangerous")
        self.assertEqual(row[9], "Paid")
        self.assertEqual(row[12], "CB")

    def test_guest_cannot_export(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            get_report("2026-01-01", "2026-01-31")

    def test_export_contains_sim_last_activity_without_third_sheet(self):
        for day in ("2025-12-01", "2026-01-20"):
            frappe.get_doc({"doctype": "Vehicle Activity Details", "customer": self.customer,
                            "vehicle": self.vehicle, "item": self.key + "-SIM", "last_activity_date": day}).db_insert()
        download_report("2026-01-01", "2026-01-31")
        book = load_workbook(BytesIO(frappe.response.filecontent))
        self.assertEqual(book.sheetnames, ["Vehicles and SIM", "Monthly Subscription"])
        headers = next(book["Vehicles and SIM"].values)
        self.assertEqual(headers[3], "Item")
        self.assertNotIn("Local Last Activity Date", headers)
        self.assertNotIn("CB Last Activity Date", headers)
        rows = [row for row in book["Vehicles and SIM"].values if row[0] == self.customer]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][3], self.key + "-SIM")
        self.assertEqual(rows[0][4], "Local")
        self.assertEqual(str(rows[0][6])[:10], "2026-01-20")

    def test_all_dates_include_historical_and_current_invoices(self):
        first = self.invoice("-FIRST", 1, 0)
        second = self.invoice("-SECOND", 1, 100)
        frappe.db.set_value("Sales Invoice", first, "posting_date", "2020-01-15")
        download_report()
        book = load_workbook(BytesIO(frappe.response.filecontent))
        rows = [row for row in book["Monthly Subscription"].values if row[0] == self.customer]
        self.assertEqual({row[5] for row in rows}, {first, second})

    def test_report_separates_local_and_cb_activity_dates(self):
        for suffix, sim_type, activity_date in (("LOCAL", "Local", "2026-01-20"), ("CB", "IOT", "2026-02-05")):
            item = self.key + "-SIM-" + suffix
            frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                            "item_name": item, "custom_item_type": "SIM", "custom_sim_type": sim_type}).db_insert()
            frappe.get_doc({"doctype": "Vehicle Activity Details", "customer": self.customer,
                            "vehicle": self.vehicle, "item": item, "classification": "CB",
                            "last_activity_date": activity_date}).db_insert()
        report = get_report()
        rows = [row for row in report["activities"] if row[0] == self.customer]
        self.assertEqual(len(rows), 2)
        self.assertEqual({row[7] for row in rows}, {"Local", "CB"})
        for row in rows:
            self.assertEqual(str(row[8]), "2026-01-20")
            self.assertEqual(str(row[9]), "2026-02-05")
        vehicle = next(row for row in report["vehicles"] if row[0] == self.customer)
        self.assertEqual(len(vehicle), 7)
        self.assertEqual(report["vehicle_headers"][3], "Item")
        self.assertNotIn("Local Last Activity Date", report["vehicle_headers"])
        self.assertNotIn("CB Last Activity Date", report["vehicle_headers"])

    def test_customer_download_uses_shared_format_and_filters_both_sheets(self):
        from fleet.fleet.doctype.vehicle_activities.vehicle_activities import download_sim_activity_sheet

        self.invoice("-PAID", 1, 0)
        download_sim_activity_sheet(self.customer)
        book = load_workbook(BytesIO(frappe.response.filecontent))
        self.assertEqual(book.sheetnames, ["Vehicles and SIM", "Monthly Subscription"])
        for sheet in book:
            rows = list(sheet.values)
            self.assertGreater(len(rows), 1)
            self.assertEqual({row[0] for row in rows[1:]}, {self.customer})
        self.assertEqual(list(book["Vehicles and SIM"].values)[0][3], "Item")
        self.assertIn("Classification", list(book["Vehicles and SIM"].values)[0])
