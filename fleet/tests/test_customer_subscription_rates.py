import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from fleet.custom_py.billing import get_customer_subscription_price, get_subscription_rate
from fleet.custom_py.subscription_rates import log_customer_rates, seed_customer_rates, validate_customer_rates


class TestCustomerSubscriptionRates(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, user)
        key = "SUB-GROUP-" + frappe.generate_hash(length=8)
        self.groups = [key + "-GPS", key + "-CAMERA"]
        for group in self.groups:
            frappe.get_doc({"doctype": "Item Group", "name": group, "item_group_name": group,
                "parent_item_group": "All Item Groups", "is_group": 0, "custom_is_subscription": 1}).db_insert()
        self.customer = frappe.get_doc({"doctype": "Customer", "name": key, "customer_name": key,
            "custom_usd_1": 13, "custom_local1": 17})
        self.customer.db_insert()
        self.row = self.customer.append("custom_subscription_rates", {
            "item_group": self.groups[0], "local1": 100, "local0": 200, "usd1": 30, "usd0": 40})

    def test_four_rates_are_selected_by_item_group_currency_and_classification(self):
        self.customer.append("custom_subscription_rates", {
            "item_group": self.groups[1], "local1": 900, "usd1": 90})
        for classification, mode, expected in (("Local", "LOCAL", 100), ("CB", "LOCAL", 200),
                                               ("Local", "USD", 30), ("CB", "USD", 40)):
            self.assertEqual(get_subscription_rate(self.customer, classification, mode, today(), self.groups[0])[0], expected)
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", today(), self.groups[1])[0], 90)

    def test_zero_group_rate_uses_global_instead_of_other_customer_rates(self):
        self.row.usd1 = 0
        frappe.db.set_single_value("Fleet Billing Settings", "usd1", 85)
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", today(), self.groups[0])[0], 85)

    def test_system_defaults_are_scoped_by_item_group(self):
        settings = frappe.get_doc("Fleet Billing Settings")
        for group, value in zip(self.groups, (65, 95)):
            row = settings.append("subscription_rates", {
                "item_group": group,
                "local1": value * 10, "local0": value * 20, "usd1": value, "usd0": value * 2})
            row.db_insert()
        frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
        self.addCleanup(frappe.clear_document_cache, "Fleet Billing Settings", "Fleet Billing Settings")
        for field in ("local1", "local0", "usd1", "usd0"):
            self.row.set(field, 0)
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", today(), self.groups[1])[0], 95)
        self.customer.append("custom_subscription_rates", {"item_group": self.groups[1]})
        for group, value in zip(self.groups, (65, 95)):
            for classification, mode, expected in (("Local", "USD", value), ("CB", "USD", value * 2),
                                                    ("Local", "LOCAL", value * 10), ("CB", "LOCAL", value * 20)):
                self.assertEqual(get_subscription_rate(self.customer, classification, mode, today(), group)[0], expected)

    def test_group_history_does_not_leak_into_other_groups_or_legacy_calls(self):
        frappe.get_doc({"doctype": "Billing Subscription Rate", "customer": self.customer.name,
            "item_group": self.groups[0], "effective_from": "2026-01-01", "usd_1": 71}).insert()
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", today(), self.groups[0])[0], 71)
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", today(), self.groups[1])[0], 13)
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", today())[0], 13)

    def test_future_group_changes_preserve_prior_legacy_history(self):
        frappe.get_doc({"doctype": "Billing Subscription Rate", "customer": self.customer.name,
            "effective_from": "2026-01-01", "usd_1": 19}).insert()
        frappe.get_doc({"doctype": "Billing Subscription Rate", "customer": self.customer.name,
            "item_group": self.groups[0], "effective_from": "2026-12-30", "usd_1": 71}).insert()
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", "2026-11-01", self.groups[0])[0], 19)
        self.assertEqual(get_subscription_rate(self.customer, "Local", "USD", "2026-12-30", self.groups[0])[0], 71)

    def test_existing_group_table_is_used_before_first_history_snapshot(self):
        self.row.creation = "2026-10-01 00:00:00"
        self.row.local1 = 100
        frappe.get_doc({"doctype": "Billing Subscription Rate", "customer": self.customer.name,
                        "item_group": self.groups[0], "effective_from": "2026-12-30",
                        "local_1": 100}).insert()
        self.assertEqual(get_subscription_rate(self.customer, "Local", "LOCAL", "2026-11-01", self.groups[0]),
                         (100, "LOCAL1"))

    def test_validation_rejects_non_subscription_groups_duplicates_and_negative_rates(self):
        validate_customer_rates(self.customer)
        self.row.usd1 = -1
        with self.assertRaises(frappe.ValidationError):
            validate_customer_rates(self.customer)
        self.row.usd1 = 30
        frappe.db.set_value("Item Group", self.groups[0], "custom_is_subscription", 0)
        with self.assertRaisesRegex(frappe.ValidationError, "Is Subscription"):
            validate_customer_rates(self.customer)
        frappe.db.set_value("Item Group", self.groups[0], "custom_is_subscription", 1)
        self.customer.append("custom_subscription_rates", {"item_group": self.groups[0]})
        with self.assertRaisesRegex(frappe.ValidationError, "only once"):
            validate_customer_rates(self.customer)

    def test_rate_changes_log_group_history_once(self):
        self.customer._doc_before_save = frappe.get_doc(self.customer.as_dict())
        self.row.usd1 = 55
        log_customer_rates(self.customer)
        log = frappe.get_all("Billing Subscription Rate", filters={"customer": self.customer.name},
                            fields=["item_group", "usd_1"])
        self.assertEqual([(row.item_group, row.usd_1) for row in log], [(self.groups[0], 55)])
        self.customer._doc_before_save = frappe.get_doc(self.customer.as_dict())
        log_customer_rates(self.customer)
        self.assertEqual(frappe.db.count("Billing Subscription Rate", {"customer": self.customer.name}), 1)

    def test_invoice_pricing_reads_the_subscription_items_group(self):
        self.row.db_insert()
        company = self.customer.name + "-CO"
        frappe.get_doc({"doctype": "Company", "name": company, "company_name": company,
                        "default_currency": "USD"}).db_insert()
        item = self.customer.name + "-ITEM"
        frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                        "item_name": item, "item_group": self.groups[0]}).db_insert()
        doc = frappe.get_doc({"doctype": "Sales Invoice", "customer": self.customer.name,
                              "company": company, "currency": "USD", "posting_date": today()})
        row = frappe._dict(item_code=item, custom_billing_month=today())
        self.assertEqual(get_customer_subscription_price(doc, row, "USD1"), 30)

    def test_order_and_invoice_save_apply_group_defaults_when_customer_row_is_missing(self):
        from fleet.custom_py.sales_order_payments import apply_customer_subscription_rates

        company = self.customer.name + "-CO"
        frappe.get_doc({"doctype": "Company", "name": company, "company_name": company,
                        "default_currency": "USD"}).db_insert()
        item = self.customer.name + "-ITEM"
        frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                        "item_name": item, "item_group": self.groups[1]}).db_insert()
        settings = frappe.get_doc("Fleet Billing Settings")
        rule = settings.append("subscription_rates", {
            "item_group": self.groups[1], "usd1": 75})
        rule.db_insert()
        frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
        self.addCleanup(frappe.clear_document_cache, "Fleet Billing Settings", "Fleet Billing Settings")
        for doctype in ("Sales Order", "Sales Invoice"):
            doc = frappe.get_doc({"doctype": doctype, "customer": self.customer.name,
                "company": company, "currency": "USD", "posting_date": today(), "transaction_date": today()})
            row = doc.append("items", {"item_code": item, "qty": 1, "rate": 999,
                "custom_is_subscription": 1, "custom_rate_code": "USD1", "custom_billing_month": today()})
            apply_customer_subscription_rates(doc)
            self.assertEqual(row.rate, 75)
            self.assertEqual(row.amount, 75)

    def test_legacy_backfill_preserves_existing_group_rows_and_is_idempotent(self):
        self.row.db_insert()
        seed_customer_rates(self.customer, self.groups)
        seed_customer_rates(self.customer, self.groups)
        saved = frappe.get_doc("Customer", self.customer.name)
        self.assertEqual(len(saved.custom_subscription_rates), 2)
        self.assertEqual({row.item_group: row.usd1 for row in saved.custom_subscription_rates},
                         {self.groups[0]: 30, self.groups[1]: 13})
