import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from fleet.custom_py.billing import get_subscription_rate
from fleet.api.dashboard_chat import get_all_technicians_summary
from fleet.api.error_handling import handle_api_errors
from fleet.custom_py.invoice_naming import autoname_sales_invoice
from fleet.custom_py.sales_invoice_dashboard import get_dashboard_data
from fleet.fleet.doctype.billing_audit_log.billing_audit_log import log_billing_event


class TestV16BillingIntegration(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, self.previous_user)
        self.key = "V16-" + frappe.generate_hash(length=8)
        self.customer = frappe.get_doc({
            "doctype": "Customer", "name": self.key,
            "customer_name": self.key, "custom_usd_0": 25,
        })
        self.customer.db_insert()

    def test_effective_rate_and_expiry_use_customer_fallback(self):
        frappe.get_doc({
            "doctype": "Billing Subscription Rate", "customer": self.customer.name,
            "effective_from": "2026-01-01", "effective_to": "2026-01-31",
            "usd_0": 40,
        }).db_insert()
        self.assertEqual(get_subscription_rate(self.customer, "CB", "USD", "2026-01-15")[0], 40)
        self.assertEqual(get_subscription_rate(self.customer, "CB", "USD", "2026-02-01")[0], 25)

    def test_child_invoice_name_contains_customer_and_parent(self):
        self.customer.customer_name = "Child Customer"
        self.customer.custom_parent_customer = self.key + "-PARENT"
        frappe.get_doc({
            "doctype": "Customer", "name": self.customer.custom_parent_customer,
            "customer_name": "Parent Customer",
        }).db_insert()
        self.customer.db_update()
        invoice = frappe.new_doc("Sales Invoice")
        invoice.customer = self.customer.name
        autoname_sales_invoice(invoice)
        self.assertTrue(invoice.name.startswith(f"ACC-SLIN-CHILD-CUSTOMER-PARENT-CUSTOMER-{nowdate()}-"))

    def test_audit_log_has_reference_and_naming_series(self):
        log_billing_event("Customer", self.customer.name, "Customer Converted", new_value={"test": True})
        row = frappe.get_last_doc("Billing Audit Log", filters={"reference_name": self.customer.name})
        self.assertTrue(row.name.startswith("BAL-"))
        self.assertEqual(json.loads(row.new_value), {"test": True})
        self.assertEqual(row.performed_by, "Administrator")

    def test_dashboard_preserves_existing_connections(self):
        data = {"transactions": [{"label": "Payment", "items": ["Payment Entry"]}]}
        result = get_dashboard_data(data)
        self.assertEqual(result["transactions"][0]["items"], ["Payment Entry"])
        self.assertEqual(result["transactions"][-1]["items"], ["Billing Audit Log"])
        self.assertEqual(result["non_standard_fieldnames"]["Billing Audit Log"], "reference_name")

    def test_warehouse_employees_are_excluded_from_technician_summary(self):
        users = []
        for is_warehouse in (0, 1):
            user = f"{self.key.lower()}-{is_warehouse}@example.com"
            users.append(user)
            frappe.get_doc({
                "doctype": "User", "name": user, "email": user,
                "full_name": user, "enabled": 1,
            }).db_insert()
            frappe.get_doc({
                "doctype": "Has Role", "parent": user, "parenttype": "User",
                "parentfield": "roles", "role": "Technician",
            }).db_insert()
            frappe.get_doc({
                "doctype": "Employee", "name": f"{self.key}-{is_warehouse}",
                "employee_name": user, "user_id": user,
                "custom_is_warehouse": is_warehouse,
            }).db_insert()
        visible = {row.name for row in get_all_technicians_summary()}
        self.assertIn(users[0], visible)
        self.assertNotIn(users[1], visible)

    def test_success_log_is_queued_and_response_is_preserved(self):
        @handle_api_errors
        def integration_success():
            return {"status": "success", "data": self.customer.name}

        self.assertEqual(integration_success()["data"], self.customer.name)
        queue = "insert_queue_for_Error Log"
        records = frappe.cache.lrange(queue, -1, -1)
        self.assertTrue(records)
        record = records[0]
        try:
            self.assertIn("Fleet API Success", record.decode())
            self.assertIn("integration_success", record.decode())
        finally:
            frappe.cache.lrem(frappe.cache.make_key(queue), 1, record)

    def test_unexpected_error_is_logged_and_raised(self):
        @handle_api_errors
        def integration_failure():
            raise RuntimeError(self.key)

        with self.assertRaisesRegex(RuntimeError, self.key):
            integration_failure()
        row = frappe.get_last_doc("Error Log", filters={"method": "Fleet API Error (500)"})
        self.assertIn(self.key, row.error)
        self.assertIn("Status: 500", row.error)
