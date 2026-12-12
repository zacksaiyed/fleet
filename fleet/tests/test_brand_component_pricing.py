from datetime import date

import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.api.billing import _resolve_installation_rate
from fleet.patches.migrate_component_prices_to_brand import assert_compatible_prices


class TestBrandComponentPricing(FrappeTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.db.rollback)
        self.key = "TEST-BRAND-PRICE-" + frappe.generate_hash(length=8)
        self.brand = self.key + "-BRAND"
        frappe.get_doc({"doctype": "Brand", "name": self.brand, "brand": self.brand,
                        "custom_billing_price": 100, "custom_price_currency": "ZMW"}).db_insert()
        self.company = self.key + "-COMPANY"
        frappe.get_doc({"doctype": "Company", "name": self.company,
                        "company_name": self.company, "default_currency": "ZMW"}).db_insert()
        self.customer = self.key + "-CUSTOMER"
        frappe.get_doc({"doctype": "Customer", "name": self.customer,
                        "customer_name": self.customer, "custom_billing_company": self.company}).db_insert()
        self.items = []
        for suffix in ("A", "B"):
            model = self.key + "-MODEL-" + suffix
            frappe.get_doc({"doctype": "Item Model", "name": model, "model": model,
                            "brand": self.brand, "price": 999, "price_currency": "ZMW"}).db_insert()
            item = self.key + "-ITEM-" + suffix
            frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                            "item_name": item, "brand": self.brand, "custom_model": model}).db_insert()
            self.items.append(item)

    def add_rate(self, customer=None, brand=None, rate=120, start="2026-01-01", end=None):
        row = frappe.get_doc({
            "doctype": "Customer Component Price", "parent": customer or self.customer,
            "parenttype": "Customer", "parentfield": "custom_customer_component_price",
            "brand": brand or self.brand, "customer_price": rate, "price_currency": "ZMW",
            "effective_from": start, "effective_to": end,
        })
        row.db_insert()
        return row

    def resolve(self, item=None, install_date=date(2026, 1, 15), currency="LOCAL"):
        return _resolve_installation_rate(
            self.customer, frappe.get_doc("Customer", self.customer), None,
            item or self.items[0], install_date, currency, 20,
        )

    def test_models_of_same_brand_use_same_customer_price(self):
        self.add_rate()
        self.assertEqual([self.resolve(item) for item in self.items], [120, 120])
        self.assertEqual(self.resolve(currency="USD"), 6)

    def test_other_brand_price_is_not_used(self):
        other = self.key + "-OTHER"
        frappe.get_doc({"doctype": "Brand", "name": other, "brand": other}).db_insert()
        self.add_rate(brand=other, rate=900)
        self.assertEqual(self.resolve(), 0)

    def test_effective_dates_and_history_override(self):
        self.add_rate(rate=100, end="2026-01-31")
        self.add_rate(rate=150, start="2026-02-01")
        self.assertEqual(self.resolve(), 100)
        self.assertEqual(self.resolve(install_date=date(2026, 2, 15)), 150)
        frappe.get_doc({"doctype": "Customer Component Price History", "customer": self.customer,
                        "brand": self.brand, "rate": 110, "price_currency": "ZMW",
                        "effective_from": "2026-01-01", "effective_to": "2026-01-31"}).db_insert()
        self.assertEqual(self.resolve(), 110)

    def test_parent_price_fallback_and_customer_override(self):
        parent = self.key + "-PARENT"
        frappe.get_doc({"doctype": "Customer", "name": parent, "customer_name": parent}).db_insert()
        frappe.db.set_value("Customer", self.customer, "custom_parent_customer", parent)
        self.add_rate(customer=parent, rate=200)
        self.assertEqual(self.resolve(), 200)
        self.add_rate(rate=125)
        self.assertEqual(self.resolve(), 125)

    def test_brand_update_preserves_negotiated_customer_price(self):
        self.add_rate(rate=100)
        negotiated = self.add_rate(rate=80, start="2027-01-01")
        brand = frappe.get_doc("Brand", self.brand)
        brand.custom_billing_price = 150
        brand.save()
        self.assertEqual(frappe.db.get_value("Item", self.items[0], "custom_default_billing_price"), 150)
        self.assertEqual(frappe.db.get_value("Customer Component Price", negotiated.name, "customer_price"), 80)
        self.assertEqual(self.resolve(), 150)

    def test_migration_rejects_conflicting_model_prices(self):
        rows = [frappe._dict(name="A", model="A", rate=100, price_currency="ZMW",
                             effective_from="2026-01-01", effective_to=None),
                frappe._dict(name="B", model="B", rate=150, price_currency="ZMW",
                             effective_from="2026-01-01", effective_to=None)]
        with self.assertRaisesRegex(frappe.ValidationError, "Conflicting prices"):
            assert_compatible_prices(rows, "rate", self.customer, self.brand, "Customer Component Price History")
        rows[0].effective_to = "2025-12-31"
        assert_compatible_prices(rows, "rate", self.customer, self.brand, "Customer Component Price History")
