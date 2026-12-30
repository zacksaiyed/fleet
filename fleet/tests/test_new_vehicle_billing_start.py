import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from fleet.custom_py.billing import get_default_billing_start_date


class TestNewVehicleBillingStart(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.customer = frappe.get_doc({
            "doctype": "Customer", "name": "TEST-NEW-BILLING-" + frappe.generate_hash(length=8),
            "customer_name": "New vehicle billing test", "custom_invoice_frequency_months": 3,
            "custom_last_billed_upto_date": "2026-03-31",
        })
        self.customer.db_insert()
        self.addCleanup(frappe.db.rollback)

    def vehicle(self, installed, billed=False, last_billed=None):
        name = "TEST-BILLING-" + frappe.generate_hash(length=8)
        doc = frappe.get_doc({"doctype": "Vehicle", "name": name, "license_plate": name,
            "custom_customer": self.customer.name, "custom_last_billed_upto_date": last_billed})
        doc.db_insert()
        doc.append("custom_vehicle_item", {"item": name, "status": "Installed",
            "is_chargeable": 1, "billed": int(billed), "date_of_installation": installed}).db_insert()
        return doc

    def test_two_new_vehicles_are_not_shifted_to_next_customer_cycle(self):
        self.vehicle("2026-01-01", billed=True, last_billed="2026-03-31")
        self.vehicle("2026-01-15")
        self.vehicle("2026-02-01")
        self.assertEqual(getdate(get_default_billing_start_date(self.customer.name)), getdate("2026-01-15"))

    def test_no_new_vehicles_preserves_next_cycle(self):
        self.vehicle("2026-01-01", billed=True, last_billed="2026-03-31")
        self.assertEqual(getdate(get_default_billing_start_date(self.customer.name)), getdate("2026-04-01"))

    def test_new_vehicle_in_child_customer_is_included(self):
        child = frappe.get_doc({"doctype": "Customer", "name": "TEST-CHILD-" + frappe.generate_hash(length=8),
                               "customer_name": "Branch", "custom_parent_customer": self.customer.name})
        child.db_insert()
        vehicle = self.vehicle("2026-02-10")
        vehicle.db_set("custom_customer", child.name)
        self.assertEqual(getdate(get_default_billing_start_date(self.customer.name)), getdate("2026-02-10"))

    def test_draft_period_moves_default_to_next_six_month_cycle(self):
        self.vehicle("2026-11-04")
        frappe.db.set_value("Customer", self.customer.name, "custom_invoice_frequency_months", 6)
        invoice = frappe.get_doc({
            "doctype": "Sales Invoice", "name": self.customer.name + "-DRAFT",
            "customer": self.customer.name, "docstatus": 0, "is_return": 0,
            "custom_partial_invoice": 0, "custom_is_advance_payment": 0,
            "custom_billing_start_date": "2026-11-01",
            "custom_billing_end_date": "2026-12-31",
        })
        invoice.db_insert()
        self.assertEqual(getdate(get_default_billing_start_date(self.customer.name)), getdate("2027-01-01"))
        from fleet.custom_py.billing import _calendar_cycle_end
        self.assertEqual(_calendar_cycle_end("2027-01-01", 6), getdate("2027-06-30"))
        frappe.db.set_value("Sales Invoice", invoice.name, "custom_billing_end_date", "2027-06-30")
        self.assertEqual(getdate(get_default_billing_start_date(self.customer.name)), getdate("2027-07-01"))
        frappe.db.set_value("Sales Invoice", invoice.name, "docstatus", 2)
        self.assertEqual(getdate(get_default_billing_start_date(self.customer.name)), getdate("2026-04-01"))
