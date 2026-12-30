import unittest
from types import SimpleNamespace

from fleet.custom_py.billing import _subscription_activity_decision


class TestSubscriptionActivity(unittest.TestCase):
    def setUp(self):
        self.customer = SimpleNamespace(
            custom_installation_cutoff_day=10,
            custom_active_satus_cutoff_day=15,
        )

    def test_installation_month_uses_installation_cutoff(self):
        for day, expected in ((2, True), (10, True), (11, False)):
            with self.subTest(day=day):
                charge, _ = _subscription_activity_decision(
                    self.customer, f"2026-12-{day:02d}", "2026-12-01", None
                )
                self.assertEqual(charge, expected)

    def test_next_month_activity_covers_previous_month(self):
        charge, _ = _subscription_activity_decision(
            self.customer, "2026-12-02", "2027-01-01", "2027-02-05"
        )
        self.assertTrue(charge)

    def test_activity_cutoff_for_current_month(self):
        for day, expected in ((5, False), (15, False), (16, True)):
            with self.subTest(day=day):
                charge, _ = _subscription_activity_decision(
                    self.customer, "2026-12-02", "2027-02-01", f"2027-02-{day:02d}"
                )
                self.assertEqual(charge, expected)

    def test_no_activity_after_installation_is_not_chargeable(self):
        charge, _ = _subscription_activity_decision(
            self.customer, "2026-12-02", "2027-01-01", None
        )
        self.assertFalse(charge)
