from frappe.tests import IntegrationTestCase

from fleet.printing.account_summary import add_credit_adjustments


class TestPrintAccountAdjustments(IntegrationTestCase):
    def test_adjustment_combines_only_report_advance_and_credit(self):
        totals = {"advance": 100, "credit_note": 250, "outstanding": 5150, "paid": 50}
        result = add_credit_adjustments(totals)
        self.assertEqual(result["adjustment"], 350)
        self.assertEqual(result["outstanding"], 5150)
        self.assertEqual(result["paid"], 50)
        self.assertNotIn("draft_credit", result)
        self.assertNotIn("projected_outstanding", result)

    def test_no_available_report_credit_stays_zero(self):
        totals = {"advance": 0, "credit_note": 0, "outstanding": 5500}
        self.assertEqual(add_credit_adjustments(totals)["adjustment"], 0)
        self.assertEqual(totals["outstanding"], 5500)
