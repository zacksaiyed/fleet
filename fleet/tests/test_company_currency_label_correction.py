import frappe
from frappe.tests import IntegrationTestCase

from fleet.patches.correct_zambia_company_currency_labels import COMPANIES, execute, preview


class TestCompanyCurrencyLabelCorrection(IntegrationTestCase):
    def test_correction_preserves_amounts_and_other_currencies(self):
        self.addCleanup(frappe.db.rollback)
        before = frappe.db.sql("SELECT name, debit, credit, debit_in_account_currency, credit_in_account_currency FROM `tabGL Entry` ORDER BY name")
        foreign = frappe.get_all("Account", filters={"account_currency": "USD"}, pluck="name")
        execute()
        after = frappe.db.sql("SELECT name, debit, credit, debit_in_account_currency, credit_in_account_currency FROM `tabGL Entry` ORDER BY name")
        self.assertEqual(before, after)
        for company in COMPANIES:
            if frappe.db.exists("Company", company):
                self.assertEqual(frappe.db.get_value("Company", company, "default_currency"), "ZMW")
        for name in foreign:
            self.assertEqual(frappe.db.get_value("Account", name, "account_currency"), "USD")
        self.assertEqual(preview(), [])
        execute()
        self.assertEqual(preview(), [])
