"""Regression coverage for retrying a failed Item Group price migration."""

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.patches import migrate_component_prices_to_item_group as migration
from fleet.patches.resolve_approved_item_group_prices import REASON


UAT_SITE = "billing-uat.localhost"
CUSTOMER = "TEST-GROUP-APPROVAL"
GROUP = "GPS Device"


class TestComponentPriceMigration(FrappeTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        frappe.set_user("Administrator")
        config = patch.dict(frappe.local.conf, fleet_item_group_price_overrides=[])
        config.start()
        self.addCleanup(config.stop)
        scope = patch.object(migration, "UAT_PRICE_SCOPE", migration._price_scope(UAT_SITE, CUSTOMER, GROUP))
        scope.start()
        self.addCleanup(scope.stop)

    def make_prices(self, customer, group=GROUP, rates=(400, 200)):
        frappe.get_doc({"doctype": "Customer", "name": customer, "customer_name": customer}).db_insert()
        for rate in rates:
            brand = "MIGRATION-" + frappe.generate_hash(length=10)
            frappe.get_doc({
                "doctype": "Brand", "name": brand, "brand": brand, "custom_item_type": group,
            }).db_insert()
            fields = {"brand": brand, "price_currency": "ZMW", "effective_from": "2026-11-20"}
            frappe.get_doc({
                "doctype": "Customer Component Price", "parent": customer, "parenttype": "Customer",
                "parentfield": "custom_customer_component_price", "customer_price": rate, **fields,
            }).db_insert()
            frappe.get_doc({
                "doctype": "Customer Component Price History", "customer": customer, "rate": rate, **fields,
            }).db_insert()

    def prices(self, customer):
        return sorted(frappe.get_all(
            "Customer Component Price", filters={"parent": customer}, pluck="customer_price",
        ))

    def test_uat_retry_preserves_history_and_is_idempotent(self):
        self.make_prices(CUSTOMER)
        with self.assertRaisesRegex(frappe.ValidationError, "Conflicting prices"):
            migration._migrate_prices("other.localhost")
        self.assertEqual(self.prices(CUSTOMER), [200, 400])

        migration._migrate_prices(UAT_SITE)
        migration._migrate_prices(UAT_SITE)
        self.assertEqual(self.prices(CUSTOMER), [250, 250])
        history = frappe.get_all(
            "Customer Component Price History", filters={"customer": CUSTOMER, "item_group": GROUP},
            fields=["rate", "price_currency", "is_legacy_brand_rate"],
        )
        self.assertEqual(sorted(row.rate for row in history if row.is_legacy_brand_rate), [200, 400])
        self.assertEqual([(r.rate, r.price_currency) for r in history if not r.is_legacy_brand_rate], [(250, "ZMW")])
        audits = frappe.get_all(
            "Billing Audit Log", filters={"reference_name": CUSTOMER, "event_type": "Pricing Changed"},
            fields=["old_value"],
        )
        self.assertEqual(len(audits), 1)
        old = json.loads(audits[0].old_value)["current_prices"]
        self.assertEqual(sorted(row["customer_price"] for row in old), [200, 400])

    def test_other_customer_still_requires_approval(self):
        customer = "OTHER-" + frappe.generate_hash(length=8)
        self.make_prices(customer)
        with self.assertRaisesRegex(frappe.ValidationError, "Conflicting prices"):
            migration._migrate_prices(UAT_SITE)
        self.assertEqual(self.prices(customer), [200, 400])

    def test_other_group_still_requires_approval(self):
        self.make_prices(CUSTOMER, "SIM")
        with self.assertRaisesRegex(frappe.ValidationError, "Conflicting prices"):
            migration._migrate_prices(UAT_SITE)
        self.assertEqual(self.prices(CUSTOMER), [200, 400])

    def test_matching_prices_are_not_overwritten(self):
        self.make_prices(CUSTOMER, rates=(175, 175))
        migration._migrate_prices(UAT_SITE)
        self.assertEqual(self.prices(CUSTOMER), [175, 175])

    def test_retry_picks_up_late_site_configuration(self):
        self.make_prices(CUSTOMER)
        frappe.local.conf.fleet_item_group_price_overrides = [
            {"customer": CUSTOMER, "item_group": GROUP, "rate": 195, "currency": "ZMW"}
        ]
        migration.execute()
        self.assertEqual(self.prices(CUSTOMER), [195, 195])

    def test_unresolved_conflict_still_blocks_after_override(self):
        self.make_prices(CUSTOMER)
        # An existing approval marker alone must not suppress validation.
        frappe.get_doc({
            "doctype": "Customer Component Price History", "customer": CUSTOMER, "item_group": GROUP,
            "rate": 250, "price_currency": "ZMW", "change_reason": REASON, "is_legacy_brand_rate": 0,
        }).db_insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Conflicting prices"):
            migration._migrate_prices(UAT_SITE)
        self.assertEqual(self.prices(CUSTOMER), [200, 400])
