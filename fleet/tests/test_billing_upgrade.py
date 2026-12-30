"""Check the Frappe 15 upgrade path without touching a site."""

import unittest
from unittest.mock import Mock, patch

import frappe

from fleet.patches import preserve_item_group_billing_flags as migration


class TestBillingUpgrade(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.rule = frappe._dict(item_type="GPS Device", installation_charge=0, subscription_charge=1)
        for replacement in (
            patch("frappe.db", self.db),
            patch("frappe.get_all", return_value=[self.rule]),
            patch.object(migration, "create_custom_fields"),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

    def test_copies_only_missing_switches(self):
        self.db.has_column.side_effect = lambda dt, field: field == "custom_is_installation"
        migration.execute()
        self.db.set_value.assert_called_once_with(
            "Item Group", {"name": "GPS Device", "is_group": 0},
            {"custom_is_subscription": 1}, update_modified=False,
        )

    def test_preserves_disabled_rules_and_leaves_existing_fields_alone_on_retry(self):
        self.db.has_column.return_value = False
        migration.execute()
        self.db.has_column.return_value = True
        migration.execute()
        self.db.set_value.assert_called_once_with(
            "Item Group", {"name": "GPS Device", "is_group": 0},
            {"custom_is_installation": 0, "custom_is_subscription": 1}, update_modified=False,
        )
