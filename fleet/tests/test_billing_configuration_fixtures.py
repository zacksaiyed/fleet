import frappe
from frappe.tests import IntegrationTestCase

from fleet.patches.ensure_billing_item_groups import BILLING_ITEM_GROUPS, execute


class TestBillingConfigurationFixtures(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous)

    def test_group_patch_is_idempotent_and_preserves_existing_defaults(self):
        before = frappe.get_doc("Item Group", "GPS Device").as_dict()
        execute()
        execute()
        after = frappe.get_doc("Item Group", "GPS Device").as_dict()
        self.assertEqual(before, after)
        for name in BILLING_ITEM_GROUPS:
            self.assertEqual(frappe.db.count("Item Group", {"name": name}), 1)

    def test_item_groups_are_not_imported_or_exported_as_fixtures(self):
        from pathlib import Path
        from fleet.hooks import fixtures

        self.assertFalse(any(row.get("dt") == "Item Group" for row in fixtures if isinstance(row, dict)))
        for path in Path(frappe.get_app_path("fleet", "fixtures")).glob("*.json"):
            records = frappe.get_file_json(str(path))
            if isinstance(records, list):
                self.assertFalse(any(row.get("doctype") == "Item Group" for row in records if isinstance(row, dict)))

    def test_preserved_pricing_rules_are_scoped_to_expected_groups_and_company(self):
        rules = frappe.get_file_json(frappe.get_app_path("fleet", "fixtures", "pricing_rule.json"))
        self.assertEqual(len(rules), 4)
        groups = set()
        for rule in rules:
            self.assertEqual(rule["apply_on"], "Item Group")
            self.assertEqual(rule["company"], "Track and Trace Zambia Limited")
            self.assertEqual(rule["currency"], "ZMW")
            self.assertTrue(rule["selling"])
            self.assertFalse(rule["buying"])
            self.assertFalse(rule["disable"])
            groups.update(row["item_group"] for row in rule["item_groups"])
        self.assertEqual(groups, {"GPS Device", "SIM", "Temperature", "Fuel Sensor"})

    def test_zero_legacy_prices_are_compatible_without_currency(self):
        from fleet.patches.migrate_component_prices_to_brand import assert_compatible_prices as brand_check
        from fleet.patches.migrate_component_prices_to_item_group import assert_compatible_prices as group_check

        rows = [frappe._dict(name="ZERO-A", brand="BRAND-A", customer_price=0,
                             price_currency=None, effective_from=None, effective_to=None),
                frappe._dict(name="ZERO-B", brand="BRAND-B", customer_price=0,
                             price_currency="ZMW", effective_from=None, effective_to=None)]
        for check in (brand_check, group_check):
            check(rows, "customer_price", "TEST-CUSTOMER", "TEST-GROUP", "Customer Component Price")
            rows[1].customer_price = 250
            with self.assertRaises(frappe.ValidationError):
                check(rows, "customer_price", "TEST-CUSTOMER", "TEST-GROUP", "Customer Component Price")
            rows[1].customer_price = 0

    def test_approved_group_price_preserves_legacy_history_and_is_idempotent(self):
        from fleet.patches.resolve_approved_item_group_prices import REASON, _apply_override

        key = "GROUP-RESTORE-" + frappe.generate_hash(length=8)
        customer = frappe.get_doc({"doctype": "Customer", "name": key, "customer_name": key})
        customer.db_insert()
        original_names = []
        for suffix, rate in (("-A", 400), ("-B", 200)):
            brand = key + suffix
            frappe.get_doc({"doctype": "Brand", "name": brand, "brand": brand,
                            "custom_item_type": "GPS Device"}).db_insert()
            frappe.get_doc({"doctype": "Customer Component Price", "parent": customer.name,
                            "parenttype": "Customer", "parentfield": "custom_customer_component_price",
                            "brand": brand, "customer_price": rate, "price_currency": "ZMW",
                            "effective_from": "2026-11-20"}).db_insert()
            history = frappe.get_doc({"doctype": "Customer Component Price History",
                                      "customer": customer.name, "brand": brand, "rate": rate,
                                      "price_currency": "ZMW", "effective_from": "2026-11-20"})
            history.db_insert()
            original_names.append((history.name, rate))
        override = {"customer": customer.name, "item_group": "GPS Device", "rate": 250, "currency": "ZMW"}
        _apply_override(override)
        _apply_override(override)
        for name, old_rate in original_names:
            history = frappe.get_doc("Customer Component Price History", name)
            self.assertEqual(history.rate, old_rate)
            self.assertEqual(history.is_legacy_brand_rate, 1)
        active = frappe.get_all("Customer Component Price History",
                                filters={"customer": customer.name, "is_legacy_brand_rate": 0},
                                fields=["rate", "item_group", "change_reason"])
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].rate, 250)
        self.assertEqual(active[0].change_reason, REASON)
        current = frappe.get_all("Customer Component Price", filters={"parent": customer.name}, pluck="customer_price")
        self.assertEqual(current, [250, 250])
        self.assertEqual(frappe.db.count("Billing Audit Log", {"reference_name": customer.name,
                                                             "event_type": "Pricing Changed"}), 1)
