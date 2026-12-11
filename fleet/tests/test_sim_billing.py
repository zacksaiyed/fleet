import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from fleet.api.billing import _collect_all_billing_items


class TestSIMBilling(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous)
        key = "SIM-INSTALL-" + frappe.generate_hash(length=8)
        self.company = key + "-CO"
        frappe.get_doc({"doctype": "Company", "name": self.company, "company_name": self.company,
                        "abbr": key[-8:], "default_currency": "ZMW", "country": "Zambia"}).db_insert()
        self.customer = frappe.get_doc({"doctype": "Customer", "name": key + "-CUST", "customer_name": key,
                                       "custom_billing_company": self.company, "custom_billing_currency": "USD"})
        self.customer.db_insert()
        self.model = key + "-MODEL"
        frappe.get_doc({"doctype": "Item Model", "name": self.model}).db_insert()
        self.sim = key + "-SIM"
        frappe.get_doc({"doctype": "Item", "name": self.sim, "item_code": self.sim,
                        "item_name": key, "custom_item_type": "SIM", "custom_model": self.model, "stock_uom": "Nos"}).db_insert()
        self.vehicle = frappe.get_doc({"doctype": "Vehicle", "name": key + "-VEH", "license_plate": key,
                                      "custom_customer": self.customer.name})
        self.vehicle.db_insert()
        self.vehicle.append("custom_vehicle_item", {"item": self.sim, "status": "Installed",
                            "date_of_installation": "2026-02-10", "is_chargeable": 1, "billed": 0}).db_insert()

    def collect(self):
        return _collect_all_billing_items(
            [self.vehicle], {self.vehicle.name: self.vehicle}, {self.customer.name: self.customer},
            self.customer, None,
            [{"year": 2026, "month": 2, "label": "February 2026"},
             {"year": 2026, "month": 3, "label": "March 2026"}],
            getdate("2026-02-01"), getdate("2026-03-31"), False, False, False, 20, self.company,
        )

    def set_price(self, amount):
        frappe.get_doc({"doctype": "Customer Component Price", "parent": self.customer.name,
                        "parenttype": "Customer", "parentfield": "custom_customer_component_price",
                        "model": self.model, "customer_price": amount, "price_currency": "ZMW",
                        "effective_from": "2026-01-01"}).db_insert()

    def test_sim_has_only_one_installation_and_no_subscription(self):
        self.set_price(100)
        rows = self.collect()
        self.assertEqual(len(rows), 1)
        row = rows[0]["invoice_item"]
        self.assertEqual(row["item_code"], self.sim)
        self.assertEqual(row["custom_is_installation"], 1)
        self.assertFalse(row.get("custom_is_subscription"))
        self.assertEqual(row["custom_final_rate"], 5)
        self.assertEqual(rows[0]["inv_currency"], "USD")

    def test_zero_price_is_still_an_installation_row(self):
        rows = self.collect()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["invoice_item"]["custom_final_rate"], 0)
        self.assertEqual(rows[0]["invoice_item"]["custom_is_installation"], 1)

    def test_existing_installation_invoice_prevents_repeat_charge(self):
        name = self.sim + "-INV"
        frappe.get_doc({"doctype": "Sales Invoice", "name": name, "customer": self.customer.name,
                        "company": self.company, "posting_date": "2026-02-15", "docstatus": 1}).db_insert()
        frappe.get_doc({"doctype": "Sales Invoice Item", "parent": name, "parenttype": "Sales Invoice",
                        "parentfield": "items", "item_code": self.sim, "custom_vehicle": self.vehicle.name,
                        "custom_is_installation": 1}).db_insert()
        self.assertEqual(self.collect(), [])

    def test_local_invoice_keeps_local_installation_price(self):
        self.customer.custom_billing_currency = "LOCAL"
        self.set_price(100)
        rows = self.collect()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["invoice_item"]["custom_final_rate"], 100)
        self.assertEqual(rows[0]["inv_currency"], "LOCAL")
