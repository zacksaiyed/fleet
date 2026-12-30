import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.sales_order_payments import enable_order_advance_allocation


class TestSalesOrderPayments(IntegrationTestCase):
    def test_usd_invoice_advance_uses_receivable_currency_in_zmw_company(self):
        from fleet.custom_py.sales_order_payments import allocate_generated_order_advances

        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        for account_currency, payment_amount in (("USD", 200), ("ZMW", 4000)):
            with self.subTest(account_currency=account_currency):
                key = "USD-ZMW-" + frappe.generate_hash(length=8)
                frappe.get_doc({"doctype": "Company", "name": key, "company_name": key,
                    "default_currency": "ZMW", "default_receivable_account": key}).db_insert()
                frappe.get_doc({"doctype": "Account", "name": key, "account_name": key,
                    "company": key, "account_type": "Receivable", "account_currency": account_currency}).db_insert()
                frappe.get_doc({"doctype": "Customer", "name": key, "customer_name": key}).db_insert()
                payment = frappe.get_doc({"doctype": "Payment Entry", "name": key, "docstatus": 1,
                    "company": key, "payment_type": "Receive", "party_type": "Customer", "party": key,
                    "paid_from": key, "paid_from_account_currency": account_currency,
                    "source_exchange_rate": 20 if account_currency == "USD" else 1,
                    "posting_date": "2026-01-01"})
                payment.db_insert()
                frappe.get_doc({"doctype": "Payment Entry Reference", "parent": key,
                    "parenttype": "Payment Entry", "parentfield": "references", "reference_doctype": "Sales Order",
                    "reference_name": key, "allocated_amount": payment_amount}).db_insert()
                invoice = frappe.get_doc({"doctype": "Sales Invoice", "company": key, "customer": key,
                    "currency": "USD", "company_currency": "ZMW", "party_account_currency": "ZMW",
                    "debit_to": key, "conversion_rate": 20, "posting_date": "2026-01-01",
                    "grand_total": 100, "base_grand_total": 2000,
                    "items": [{"item_code": "GPS", "sales_order": key, "qty": 1, "rate": 100,
                               "conversion_factor": 1, "stock_qty": 1}]})
                allocate_generated_order_advances(invoice)
                self.assertEqual(invoice.party_account_currency, account_currency)
                self.assertEqual(len(invoice.advances), 1)
                self.assertEqual(invoice.advances[0].allocated_amount, 100 if account_currency == "USD" else 2000)
                self.assertEqual(invoice.outstanding_amount, 0)

    def test_subscription_uses_customer_rate_instead_of_order_item_rate(self):
        from fleet.custom_py.sales_order_payments import apply_customer_subscription_rates

        key = "CUSTOMER-RATE-" + frappe.generate_hash(length=8)
        frappe.get_doc({"doctype": "Company", "name": key, "company_name": key,
                        "default_currency": "USD"}).db_insert()
        frappe.get_doc({"doctype": "Customer", "name": key, "customer_name": key,
                        "custom_usd_1": 80}).db_insert()
        invoice = frappe.get_doc({"doctype": "Sales Invoice", "company": key,
            "customer": key, "currency": "USD", "posting_date": "2026-12-28", "items": [
                {"rate": 25, "qty": 1, "custom_is_subscription": 1, "custom_rate_code": "USD1",
                 "custom_original_rate": 50, "custom_final_rate": 50, "custom_billing_decision": "Chargeable"},
                {"rate": 25, "qty": 1, "custom_is_installation": 1},
            ]})
        apply_customer_subscription_rates(invoice)
        self.assertEqual(invoice.items[0].rate, 80)
        self.assertEqual(invoice.items[1].rate, 25)
        invoice.items[0].custom_final_rate = 40
        apply_customer_subscription_rates(invoice)
        self.assertEqual(invoice.items[0].rate, 40)
        invoice.items[0].custom_waived = 1
        invoice.items[0].custom_billing_decision = "Waived"
        apply_customer_subscription_rates(invoice)
        self.assertEqual(invoice.items[0].rate, 0)

    def test_order_invoice_enables_only_order_linked_advances(self):
        invoice = frappe.get_doc({"doctype": "Sales Invoice", "items": [{"sales_order": "ORDER"}]})
        enable_order_advance_allocation(invoice)
        self.assertEqual(invoice.allocate_advances_automatically, 1)
        self.assertEqual(invoice.only_include_allocated_payments, 1)

    def test_unrelated_invoice_returns_and_pos_keep_their_settings(self):
        for values in ({"items": []}, {"is_return": 1}, {"is_pos": 1}, {"docstatus": 2}):
            invoice = frappe.get_doc({"doctype": "Sales Invoice", "items": [{"sales_order": "ORDER"}], **values})
            enable_order_advance_allocation(invoice)
            self.assertFalse(invoice.allocate_advances_automatically)

    def test_standard_allocator_limits_payment_and_excludes_other_orders(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        key = "SO-PAY-" + frappe.generate_hash(length=8)
        company = frappe.get_doc({"doctype": "Company", "name": key, "company_name": key,
                                  "default_currency": "USD", "default_receivable_account": key})
        company.db_insert()
        frappe.get_doc({"doctype": "Account", "name": key, "account_name": key,
                        "company": key, "account_type": "Receivable", "account_currency": "USD"}).db_insert()
        frappe.get_doc({"doctype": "Customer", "name": key, "customer_name": key}).db_insert()
        for suffix, order, status in (("MATCH", key, 1), ("OTHER", key + "-OTHER", 1), ("DRAFT", key, 0)):
            payment = frappe.get_doc({"doctype": "Payment Entry", "name": key + suffix,
                "docstatus": status, "company": key, "payment_type": "Receive", "party_type": "Customer",
                "party": key, "paid_from": key, "paid_from_account_currency": "USD",
                "source_exchange_rate": 1, "posting_date": "2026-01-01", "unallocated_amount": 900})
            payment.db_insert()
            frappe.get_doc({"doctype": "Payment Entry Reference", "parent": payment.name,
                "parenttype": "Payment Entry", "parentfield": "references", "reference_doctype": "Sales Order",
                "reference_name": order, "allocated_amount": 200}).db_insert()
        invoice = frappe.get_doc({"doctype": "Sales Invoice", "company": key, "customer": key,
            "currency": "USD", "company_currency": "USD", "party_account_currency": "USD",
            "debit_to": key, "posting_date": "2026-01-01", "grand_total": 100, "base_grand_total": 100,
            "items": [{"sales_order": key}]})
        enable_order_advance_allocation(invoice)
        invoice.set_advances()
        self.assertEqual(len(invoice.advances), 1)
        self.assertEqual(invoice.advances[0].reference_name, key + "MATCH")
        self.assertEqual(invoice.advances[0].allocated_amount, 100)
        invoice.set_advances()
        self.assertEqual(len(invoice.advances), 1)
        from fleet.custom_py.sales_order_payments import allocate_generated_order_advances

        invoice.conversion_rate = 1
        invoice.items[0].update({"item_code": "GPS", "qty": 1, "rate": 100,
            "amount": 100, "conversion_factor": 1, "stock_qty": 1})
        frappe.clear_messages()
        allocate_generated_order_advances(invoice)
        invoice.validate_advance_entries()
        self.assertEqual(invoice.total_advance, 100)
        self.assertEqual(invoice.outstanding_amount, 0)
        self.assertFalse(frappe.local.message_log)

    def test_generated_invoice_matches_paid_order_items_and_reserves_draft_links(self):
        from fleet.custom_py.sales_order_payments import link_generated_invoice_orders

        key = "MATCH-" + frappe.generate_hash(length=8)
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        order = frappe.get_doc({"doctype": "Sales Order", "name": key, "customer": key,
            "company": key, "currency": "USD", "docstatus": 1, "status": "To Bill",
            "advance_paid": 100})
        order.db_insert()
        values = {"item_code": "GPS", "custom_vehicle": "CAR", "qty": 1, "rate": 100,
            "custom_is_subscription": 1, "custom_billing_month": "2026-07-01",
            "custom_service_from": "2026-07-01", "custom_service_to": "2026-07-31"}
        source = frappe.get_doc({"doctype": "Sales Order Item", "parent": key,
            "parenttype": "Sales Order", "parentfield": "items", **values})
        source.db_insert()
        invoice = frappe.get_doc({"doctype": "Sales Invoice", "customer": key,
            "company": key, "currency": "USD", "items": [values]})
        # Customer prices changed after receiving the advance.
        invoice.items[0].rate = None
        invoice.items[0].custom_original_rate = 175
        invoice.items[0].custom_final_rate = 175
        link_generated_invoice_orders(invoice)
        self.assertEqual(invoice.items[0].rate, 175)
        self.assertEqual(invoice.items[0].custom_final_rate, 175)
        self.assertEqual(invoice.items[0].custom_original_rate, 175)
        self.assertEqual(invoice.items[0].amount, 175)
        self.assertEqual(invoice.items[0].sales_order, key)
        self.assertEqual(invoice.items[0].so_detail, source.name)
        frappe.get_doc({"doctype": "Sales Invoice Item", "parent": key + "-DRAFT",
            "parenttype": "Sales Invoice", "parentfield": "items", "so_detail": source.name}).db_insert()
        other = frappe.get_doc({"doctype": "Sales Invoice", "customer": key,
            "company": key, "currency": "USD", "items": [values]})
        link_generated_invoice_orders(other)
        self.assertFalse(other.items[0].sales_order)

    def test_matching_requires_exact_month_vehicle_type_and_price(self):
        from fleet.custom_py.sales_order_payments import order_row_matches

        source = frappe._dict(item_code="GPS", custom_vehicle="CAR", qty=1, rate=100,
            custom_is_subscription=1, custom_billing_month="2026-07-01",
            custom_service_from="2026-07-01", custom_service_to="2026-07-31")
        self.assertTrue(order_row_matches(source, source))
        for field, value in (("custom_vehicle", "OTHER"), ("custom_billing_month", "2027-07-01"),
                             ("custom_service_to", "2026-07-15"), ("rate", 200), ("qty", 2),
                             ("custom_is_subscription", 0)):
            row = source.copy()
            row[field] = value
            self.assertFalse(order_row_matches(row, source), field)
