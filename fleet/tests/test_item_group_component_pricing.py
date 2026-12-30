from datetime import date

import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.billing import _resolve_installation_rate
from fleet.billing.component_prices import refresh_customer_prices
from fleet.patches.migrate_component_prices_to_item_group import assert_compatible_prices


class TestItemGroupComponentPricing(IntegrationTestCase):
    def setUp(self):
        previous = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous)
        self.addCleanup(frappe.db.rollback)
        self.key = "TEST-SELLING-" + frappe.generate_hash(length=8)
        self.item_group = frappe.get_doc({
            "doctype": "Item Group", "item_group_name": self.key,
            "parent_item_group": "All Item Groups", "is_group": 0,
        }).insert().name
        self.company = self.key + "-COMPANY"
        frappe.get_doc({"doctype": "Company", "name": self.company,
                        "company_name": self.company, "default_currency": "ZMW"}).db_insert()
        self.price_list = frappe.get_doc({
            "doctype": "Price List", "price_list_name": self.key, "currency": "ZMW",
            "selling": 1, "buying": 0, "enabled": 1,
        }).insert().name
        self.customer = self.key + "-CUSTOMER"
        frappe.get_doc({"doctype": "Customer", "name": self.customer,
                        "customer_name": self.customer, "customer_type": "Company",
                        "default_price_list": self.price_list, "custom_billing_company": self.company,
                        "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
                        "territory": frappe.db.get_value("Territory", {"is_group": 0}, "name")}).db_insert()
        self.items = []
        for suffix in ("A", "B"):
            item = self.key + "-" + suffix
            frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                            "item_name": item, "item_group": self.item_group, "stock_uom": "Nos"}).db_insert()
            frappe.get_doc({"doctype": "UOM Conversion Detail", "parent": item, "parenttype": "Item",
                            "parentfield": "uoms", "uom": "Nos", "conversion_factor": 1}).db_insert()
            self.items.append(item)
        self.rule = self.add_rule(100)

    def add_rule(self, rate, start="2026-01-01", end=None):
        return frappe.get_doc({
            "doctype": "Pricing Rule", "title": self.key, "apply_on": "Item Group",
            "item_groups": [{"item_group": self.item_group}], "selling": 1, "buying": 0,
            "price_or_product_discount": "Price", "rate_or_discount": "Rate", "rate": rate,
            "currency": "ZMW", "company": self.company, "valid_from": start, "valid_upto": end,
        }).insert()

    def add_rate(self, rate=120, use_selling_price=0, customer=None):
        row = frappe.get_doc({
            "doctype": "Customer Component Price", "parent": customer or self.customer,
            "parenttype": "Customer", "parentfield": "custom_customer_component_price",
            "item_group": self.item_group, "customer_price": rate, "price_currency": "ZMW",
            "default_price": 100, "default_price_currency": "ZMW",
            "use_selling_price": use_selling_price, "effective_from": "2026-01-01",
        })
        row.db_insert()
        return row

    def resolve(self, item=None, install_date=date(2026, 1, 15), currency="LOCAL"):
        return _resolve_installation_rate(
            self.customer, frappe.get_doc("Customer", self.customer), None,
            item or self.items[0], install_date, currency, 20,
        )

    def test_group_rule_prices_all_items_and_converts_currency(self):
        self.assertEqual([self.resolve(item) for item in self.items], [100, 100])
        self.assertEqual(self.resolve(currency="USD"), 5)

    def test_customer_rate_takes_priority_and_zero_uses_default_selling_price(self):
        row = self.add_rate(rate=75)
        self.assertEqual(self.resolve(), 75)
        frappe.db.set_value("Customer Component Price", row.name, "customer_price", 0)
        self.assertEqual(self.resolve(), 100)

    def test_zero_customer_price_uses_table_default_before_selling_engine(self):
        row = self.add_rate(rate=0)
        frappe.db.set_value("Customer Component Price", row.name, "default_price", 250)
        self.assertEqual(self.resolve(), 250)
        self.assertEqual(self.resolve(currency="USD"), 12.5)

    def test_zero_customer_and_table_default_fall_back_to_selling_engine(self):
        row = self.add_rate(rate=0)
        frappe.db.set_value("Customer Component Price", row.name, "default_price", 0)
        self.assertEqual(self.resolve(), 100)

    def test_rule_dates_and_disabled_rules_are_respected(self):
        self.assertEqual(self.resolve(install_date=date(2025, 12, 31)), 0)
        self.rule.disable = 1
        self.rule.save()
        self.assertEqual(self.resolve(), 0)

    def test_selling_defaults_refresh_without_overwriting_negotiated_rates(self):
        default = self.add_rate(rate=100, use_selling_price=1)
        self.rule.rate = 150
        self.rule.save()
        refresh_customer_prices(frappe.get_doc("Customer", self.customer))
        self.assertEqual(frappe.db.get_value("Customer Component Price", default.name, "customer_price"), 150)
        self.assertEqual(self.resolve(), 150)
        frappe.db.set_value("Customer Component Price", default.name, {"customer_price": 80, "use_selling_price": 0})
        refresh_customer_prices(frappe.get_doc("Customer", self.customer))
        self.assertEqual(self.resolve(), 80)

    def test_default_price_uses_current_rule_for_older_component_rows(self):
        from frappe.utils import today

        row = self.add_rate(rate=0, use_selling_price=1)
        self.rule.valid_from = today()
        self.rule.rate = 150
        self.rule.save()
        refresh_customer_prices(frappe.get_doc("Customer", self.customer))
        price = frappe.db.get_value("Customer Component Price", row.name,
                                    ["default_price", "customer_price"], as_dict=True)
        self.assertEqual(price.default_price, 150)
        self.assertEqual(price.customer_price, 150)

    def test_history_preserves_customer_agreed_rate(self):
        self.add_rate(rate=75)
        frappe.get_doc({"doctype": "Customer Component Price History", "customer": self.customer,
                        "item_group": self.item_group, "rate": 70, "price_currency": "ZMW",
                        "effective_from": "2026-01-01", "effective_to": "2026-01-31"}).db_insert()
        self.assertEqual(self.resolve(), 70)

    def test_item_price_fallback_and_discount_rule(self):
        self.rule.disable = 1
        self.rule.save()
        frappe.get_doc({"doctype": "Item Price", "item_code": self.items[0], "price_list": self.price_list,
                        "currency": "ZMW", "uom": "Nos", "price_list_rate": 200,
                        "valid_from": "2026-01-01"}).insert()
        self.assertEqual(self.resolve(), 200)
        self.rule.disable = 0
        self.rule.rate_or_discount = "Discount Percentage"
        self.rule.discount_percentage = 10
        self.rule.save()
        self.assertEqual(self.resolve(), 180)

    def test_job_completion_seeds_one_selling_default_and_keeps_customer_rate(self):
        frappe.get_doc({"doctype": "Warehouse", "name": self.key + "-WH", "warehouse_name": self.key,
                        "company": frappe.db.get_single_value("Global Defaults", "default_company"),
                        "custom_customer_name": self.customer}).db_insert()
        job = frappe.get_doc({"doctype": "Job", "customer": self.customer,
                              "completed_on_support": "2026-01-01",
                              "item_installed_removed": [{"item": item, "installed_or_removed": "Installed"}
                                                         for item in self.items]})
        job._update_customer_component_price()
        rows = frappe.get_doc("Customer", self.customer).custom_customer_component_price
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].item_group, rows[0].customer_price, rows[0].use_selling_price),
                         (self.item_group, 100, 1))
        customer = frappe.get_doc("Customer", self.customer)
        customer.custom_customer_component_price[0].customer_price = 75
        customer.save()
        job._update_customer_component_price()
        self.assertEqual(self.resolve(), 75)

    def test_migration_rejects_conflicting_brand_prices(self):
        rows = [frappe._dict(name="A", brand="A", rate=100, price_currency="ZMW",
                             effective_from="2026-01-01", effective_to=None),
                frappe._dict(name="B", brand="B", rate=150, price_currency="ZMW",
                             effective_from="2026-01-01", effective_to=None)]
        with self.assertRaisesRegex(frappe.ValidationError, "Conflicting prices"):
            assert_compatible_prices(rows, "rate", self.customer, self.item_group, "Customer Component Price History")

    def test_vehicle_backfill_adds_one_group_and_preserves_agreed_rate(self):
        from fleet.patches.backfill_vehicle_component_prices import execute

        frappe.get_doc({"doctype": "Warehouse", "name": self.key + "-WH", "warehouse_name": self.key,
                        "company": frappe.db.get_single_value("Global Defaults", "default_company"),
                        "custom_customer_name": self.customer}).db_insert()
        vehicle = self.key + "-VEHICLE"
        frappe.get_doc({"doctype": "Vehicle", "name": vehicle,
                        "license_plate": vehicle, "custom_customer": self.customer}).db_insert()
        for item in self.items:
            frappe.get_doc({"doctype": "Vehicle Item", "parent": vehicle, "parenttype": "Vehicle",
                            "parentfield": "custom_vehicle_item", "item": item + " ",
                            "status": "Installed", "date_of_installation": "2026-01-15"}).db_insert()
        execute()
        rows = frappe.get_doc("Customer", self.customer).custom_customer_component_price
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].item_group, rows[0].customer_price), (self.item_group, 100))
        frappe.db.set_value("Customer Component Price", rows[0].name,
                            {"customer_price": 75, "use_selling_price": 0})
        execute()
        rows = frappe.get_doc("Customer", self.customer).custom_customer_component_price
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].customer_price, 75)

    def test_other_company_rule_is_not_used(self):
        self.rule.company = ""
        self.rule.save()
        other = self.key + "-OTHER"
        frappe.get_doc({"doctype": "Company", "name": other, "company_name": other,
                        "default_currency": "ZMW"}).db_insert()
        self.rule.company = other
        self.rule.save()
        self.assertEqual(self.resolve(), 0)

    def test_resolving_invoice_price_does_not_update_stored_rates(self):
        row = self.add_rate(rate=100, use_selling_price=1)
        self.rule.rate = 150
        self.rule.save()
        self.assertEqual(self.resolve(), 150)
        self.assertEqual(frappe.db.get_value("Customer Component Price", row.name, "customer_price"), 100)

    def test_missing_selling_price_resets_default_to_zero(self):
        row = self.add_rate(rate=100, use_selling_price=1)
        self.rule.disable = 1
        self.rule.save()
        refresh_customer_prices(frappe.get_doc("Customer", self.customer))
        self.assertEqual(frappe.db.get_value("Customer Component Price", row.name,
                                          ["default_price", "customer_price", "price_currency"]),
                         (0, 0, "ZMW"))
        self.assertEqual(self.resolve(), 0)
