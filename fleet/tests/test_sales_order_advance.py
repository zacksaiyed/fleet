import json

import frappe
from frappe.utils import getdate

from fleet.custom_py.advance_invoice import _validate_dates
from fleet.custom_py.advance_period import advance_end_date
from fleet.custom_py.sales_order_advance import (
    check_invoice_overlap, get_advance_items, get_advance_start_date, get_customer_advance_defaults,
    prepare_invoice, validate_order,
)
from fleet.tests import test_sales_order_installation as installation_tests


class TestSalesOrderAdvance(installation_tests.TestSalesOrderInstallation):
    def setUp(self):
        super().setUp()
        frappe.db.set_value("Customer", self.customer, {
            "custom_usd_1": 30, "custom_usd_0": 40,
            "custom_installation_cutoff_day": 15, "custom_active_satus_cutoff_day": 15,
        })
        rule = frappe.db.get_value("Item Type Billing Rule", {"item_type": "GPS Device"}, "name")
        frappe.db.set_value("Item Type Billing Rule", rule, "subscription_charge", 1)
        frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
        for month in ("2026-01-01", "2026-02-01", "2026-03-01"):
            frappe.get_doc({"doctype": "Vehicle Classification Log", "vehicle": self.vehicle,
                            "customer": self.customer, "month": month,
                            "classification_type": "Local"}).db_insert()

    def advance_rows(self, months=1):
        return get_advance_items(self.customer, self.company, "USD", "2026-01-15",
                                 json.dumps([self.vehicle]), "2026-01-15", months)

    def order(self, months=1):
        rows = self.advance_rows(months)
        doc = frappe.get_doc({"doctype": "Sales Order", "customer": self.customer,
                              "company": self.company, "currency": "USD",
                              "custom_is_advance_payment": 1, "custom_advance_months": months,
                              "custom_billing_start_date": "2026-01-15", "items": rows})
        validate_order(doc)
        return doc

    def test_anniversary_month_count_does_not_count_touched_calendar_months(self):
        self.assertEqual(_validate_dates("2026-01-15", "2026-02-14")[2], 1)
        self.assertEqual(_validate_dates("2026-01-15", "2027-01-14")[2], 12)
        self.assertEqual(_validate_dates("2026-01-01", "2026-01-31")[2], 1)
        self.assertEqual(advance_end_date("2026-01-31", 1), getdate("2026-02-27"))

    def test_save_restores_customer_subscription_rate_after_item_price_overwrite(self):
        order = self.order()
        subscription = next(row for row in order.items if row.custom_is_subscription)
        subscription.rate = 250
        subscription.price_list_rate = 250
        subscription.discount_percentage = 10
        validate_order(order)
        self.assertEqual(subscription.rate, 30)
        self.assertEqual(subscription.price_list_rate, 30)
        self.assertEqual(subscription.amount, 30)
        self.assertEqual(subscription.discount_percentage, 0)

    def test_start_date_uses_first_selected_vehicle_installation(self):
        other = self.make_vehicle("-EARLIER")
        frappe.db.set_value("Vehicle Item", {"parent": other}, "date_of_installation", "2025-12-12")
        self.assertEqual(get_advance_start_date(self.customer, json.dumps([self.vehicle, other])), "2025-12-12")

    def test_start_date_rejects_other_customers_vehicle(self):
        frappe.db.set_value("Vehicle", self.vehicle, "custom_customer", "OTHER")
        with self.assertRaises(frappe.ValidationError):
            get_advance_start_date(self.customer, json.dumps([self.vehicle]))

    def test_first_day_override_uses_full_monthly_rate(self):
        rows = get_advance_items(self.customer, self.company, "USD", "2026-02-01",
                                 json.dumps([self.vehicle]), "2026-01-01", 1)
        subscription = [r for r in rows if r.get("custom_is_subscription")]
        self.assertTrue(subscription)
        self.assertEqual(getdate(subscription[0]["custom_service_from"]), getdate("2026-01-15"))
        self.assertEqual(subscription[0]["rate"], 30)

    def test_customer_defaults_use_gps_month_and_populate_vehicles(self):
        frappe.db.set_value("Item", self.item, "item_group", "GPS Device")
        result = get_customer_advance_defaults(self.customer)
        self.assertEqual(result["start_date"], "2026-01-01")
        self.assertEqual([r["vehicle"] for r in result["vehicles"]], [self.vehicle])
        self.assertEqual(result["vehicles"][0]["customer"], self.customer)
        frappe.db.set_value("Item", self.item, "item_group", "SIM")
        self.assertEqual(get_customer_advance_defaults(self.customer), {"start_date": None, "vehicles": []})

    def test_advance_preview_has_one_installation_and_full_monthly_subscriptions(self):
        rows = self.advance_rows()
        installations = [r for r in rows if r.get("custom_is_installation")]
        subscriptions = [r for r in rows if r.get("custom_is_subscription")]
        self.assertEqual(len(installations), 1)
        self.assertEqual(installations[0]["rate"], 120)
        self.assertEqual(len(subscriptions), 2)
        self.assertEqual([r["rate"] for r in subscriptions], [30, 30])
        self.assertEqual(str(subscriptions[0]["custom_service_from"]), "2026-01-15")
        self.assertEqual(str(subscriptions[-1]["custom_service_to"]), "2026-02-14")
        self.assertEqual(subscriptions[0]["custom_original_rate"], 30)
        self.assertTrue(all(r["custom_advance_pricing_key"] for r in rows))

    def test_installation_after_cutoff_skips_first_month(self):
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle}, "date_of_installation", "2026-01-16")
        rows = self.advance_rows()
        subscriptions = [r for r in rows if r.get("custom_is_subscription")]
        self.assertEqual(len(subscriptions), 1)
        self.assertEqual(getdate(subscriptions[0]["custom_billing_month"]).month, 2)
        self.assertEqual(subscriptions[0]["rate"], 30)

    def test_proforma_does_not_mark_vehicle_as_billed(self):
        order = self.order(3)
        self.assertEqual(order.custom_advance_vehicle_details[0].advance_months, 3)
        self.assertEqual(getdate(order.custom_billing_end_date), getdate("2026-04-14"))
        self.assertFalse(frappe.db.get_value("Vehicle Item", {"parent": self.vehicle}, "billed"))
        self.assertFalse(frappe.db.get_value("Vehicle", self.vehicle, "custom_last_billed_upto_date"))

    def test_later_advance_keeps_subscription_without_reserved_installation(self):
        self.reserve_installation()
        rows = self.advance_rows()
        self.assertFalse(any(row.get("custom_is_installation") for row in rows))
        self.assertTrue(any(row.get("custom_is_subscription") for row in rows))

    def test_month_labels_follow_each_charge_billing_date(self):
        order = self.order(3)
        for row in order.items:
            row.custom_billing_month_label = "Wrong month"
        validate_order(order)
        for row in order.items:
            self.assertEqual(row.custom_billing_month_label, getdate(row.custom_billing_month).strftime("%B %Y"))

    def test_changed_period_requires_refetch(self):
        order = self.order()
        order.custom_advance_months = 6
        with self.assertRaisesRegex(frappe.ValidationError, "get vehicles again"):
            validate_order(order)

    def test_advance_period_and_rows_map_to_invoice(self):
        from frappe.model.mapper import get_mapped_doc

        order = self.order()
        order.name = self.key + "-ORDER"
        order.docstatus = 1
        order.db_insert()
        for row in order.items + order.custom_advance_vehicle_details:
            row.parent = order.name
            row.db_insert()
        invoice = get_mapped_doc("Sales Order", order.name, {
            "Sales Order": {"doctype": "Sales Invoice"},
            "Sales Order Item": {"doctype": "Sales Invoice Item",
                                 "field_map": {"name": "so_detail", "parent": "sales_order"}},
        })
        prepare_invoice(invoice)
        self.assertEqual(invoice.custom_advance_months, 1)
        self.assertEqual(getdate(invoice.custom_billing_end_date), getdate("2026-02-14"))
        self.assertEqual(len(invoice.custom_advance_vehicle_details), 1)
        self.assertEqual(invoice.custom_advance_vehicle_details[0].advance_months, 1)
        self.assertEqual([r.rate for r in invoice.items], [r.rate for r in order.items])
        check_invoice_overlap(invoice)
        invoice.remove(invoice.items[-1])
        with self.assertRaisesRegex(frappe.ValidationError, "all advance Sales Order rows"):
            prepare_invoice(invoice)

    def test_monthly_invoice_links_one_matching_row_without_copying_full_advance_period(self):
        order = self.order(3)
        order.name = self.key + "-MONTHLY-ORDER"
        order.docstatus = 1
        order.db_insert()
        for row in order.items:
            row.parent = order.name
            row.db_insert()
        source = next(row for row in order.items if row.custom_is_subscription)
        values = source.as_dict()
        values.update(doctype="Sales Invoice Item", sales_order=order.name, so_detail=source.name)
        for field in ("name", "parent", "parenttype", "parentfield"):
            values.pop(field, None)
        invoice = frappe.get_doc({"doctype": "Sales Invoice", "customer": order.customer,
            "company": order.company, "currency": order.currency, "custom_is_advance_payment": 0,
            "custom_billing_start_date": "2026-01-01", "custom_billing_end_date": "2026-01-31",
            "items": [values]})
        prepare_invoice(invoice)
        self.assertEqual(invoice.custom_billing_end_date, "2026-01-31")
        self.assertFalse(invoice.custom_is_advance_payment)
        invoice.items[0].rate += 1
        prepare_invoice(invoice)
        invoice.items[0].qty += 1
        with self.assertRaisesRegex(frappe.ValidationError, "Monthly invoice charges"):
            prepare_invoice(invoice)

    def test_short_advance_duplicate_period_is_blocked(self):
        invoice_name = self.key + "-EXISTING"
        frappe.get_doc({"doctype": "Sales Invoice", "name": invoice_name,
                        "customer": self.customer, "company": self.company, "is_return": 0,
                        "custom_billing_start_date": "2026-01-15", "custom_billing_end_date": "2026-02-14"}).db_insert()
        frappe.get_doc({"doctype": "Sales Invoice Item", "parent": invoice_name,
                        "parenttype": "Sales Invoice", "parentfield": "items", "item_code": self.item,
                        "custom_vehicle": self.vehicle, "custom_is_subscription": 1,
                        "custom_billing_month": "2026-01-01", "custom_service_from": "2026-01-15",
                        "custom_service_to": "2026-01-31", "custom_billing_decision": "Chargeable"}).db_insert()
        invoice = frappe.get_doc({"doctype": "Sales Invoice", "name": self.key + "-NEW",
                                  "custom_is_advance_payment": 1, "custom_billing_start_date": "2026-01-15",
                                  "custom_billing_end_date": "2026-02-14", "items": [{
                                      "item_code": self.item, "custom_vehicle": self.vehicle,
                                      "custom_is_subscription": 1, "custom_service_from": "2026-01-15",
                                      "custom_service_to": "2026-01-31"}]})
        with self.assertRaisesRegex(frappe.ValidationError, "overlaps"):
            check_invoice_overlap(invoice)
        frappe.db.set_value("Sales Invoice", invoice_name, "docstatus", 2)
        check_invoice_overlap(invoice)

    def test_invalid_advance_months_are_rejected(self):
        for months in (0, -1, 13):
            with self.subTest(months=months), self.assertRaises(frappe.ValidationError):
                self.advance_rows(months)

    def test_three_and_six_month_advances_keep_exact_end_dates(self):
        for months, end in ((3, "2026-04-14"), (6, "2026-07-14")):
            with self.subTest(months=months):
                order = self.order(months)
                self.assertEqual(getdate(order.custom_billing_end_date), getdate(end))
                self.assertEqual(order.custom_advance_vehicle_details[0].advance_months, months)
                subscriptions = [r for r in order.items if r.custom_is_subscription]
                self.assertEqual(len(subscriptions), months + 1)
                self.assertEqual(getdate(subscriptions[-1].custom_service_to), getdate(end))

    def test_explicit_month_dates_keep_second_january_in_next_year(self):
        from fleet.custom_py.billing import _get_subscription_intervals

        name = self.key + "-YEAR"
        frappe.get_doc({"doctype": "Sales Invoice", "name": name, "customer": self.customer,
                        "company": self.company, "is_return": 0,
                        "custom_billing_start_date": "2026-01-15", "custom_billing_end_date": "2027-01-14"}).db_insert()
        for month, start, end in (("2026-01-01", "2026-01-15", "2026-01-31"),
                                  ("2027-01-01", "2027-01-01", "2027-01-14")):
            frappe.get_doc({"doctype": "Sales Invoice Item", "parent": name,
                            "parenttype": "Sales Invoice", "parentfield": "items", "item_code": self.item,
                            "custom_vehicle": self.vehicle, "custom_is_subscription": 1,
                            "custom_billing_month": month, "custom_custom_biling_month": 1,
                            "custom_service_from": start, "custom_service_to": end,
                            "custom_billing_decision": "Chargeable"}).db_insert()
        vehicle = frappe.get_doc("Vehicle", self.vehicle)
        intervals = _get_subscription_intervals(vehicle, include_drafts=True)[self.item]
        self.assertIn((getdate("2027-01-01"), getdate("2027-01-14")), intervals)
        self.assertEqual(_get_subscription_intervals(vehicle, include_drafts=True, exclude_invoice=name), {})

    def test_duplicate_proforma_charge_rows_are_rejected(self):
        order = self.order()
        row = order.items[0].as_dict()
        row.pop("name", None)
        order.append("items", row)
        with self.assertRaisesRegex(frappe.ValidationError, "one charge row"):
            validate_order(order)

    def test_subscription_vehicle_must_belong_to_order_customer(self):
        from fleet.custom_py.sales_order import validate_vehicle_customer

        order = frappe.get_doc({"doctype": "Sales Order", "customer": "OTHER-CUSTOMER",
                               "items": [{"custom_vehicle": self.vehicle, "custom_is_subscription": 1}]})
        with self.assertRaises(frappe.ValidationError):
            validate_vehicle_customer(order)

    def test_submit_billed_date_stops_on_partial_period_end(self):
        from fleet.custom_py.billing import update_vehicle_billed_status_on_submit

        invoice = frappe.get_doc({"doctype": "Sales Invoice", "customer": self.customer,
                                  "custom_billing_end_date": "2026-02-14",
                                  "items": self.advance_rows()})
        update_vehicle_billed_status_on_submit(invoice, vehicles=[self.vehicle])
        date = frappe.db.get_value("Vehicle", self.vehicle, "custom_last_billed_upto_date")
        self.assertEqual(getdate(date), getdate("2026-02-14"))
