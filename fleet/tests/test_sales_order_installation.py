import json

import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.sales_order import (
    get_vehicle_installation_items, validate_installation_charges, validate_vehicle_customer,
)


class TestSalesOrderInstallation(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_document_cache, "Fleet Billing Settings", "Fleet Billing Settings")
        self.key = "SO-INSTALL-" + frappe.generate_hash(length=8)
        self.company = self.key + "-CO"
        frappe.get_doc({"doctype": "Company", "name": self.company,
                        "company_name": self.company, "default_currency": "USD"}).db_insert()
        self.customer = self.key + "-CUSTOMER"
        frappe.get_doc({"doctype": "Customer", "name": self.customer,
                        "customer_name": self.customer}).db_insert()
        self.item = self.key + "-ITEM"
        frappe.get_doc({"doctype": "Item", "name": self.item, "item_code": self.item,
                        "item_name": self.item, "item_group": "All Item Groups",
                        "custom_item_type": "GPS Device", "is_sales_item": 1}).db_insert()
        frappe.get_doc({"doctype": "Customer Component Price", "parent": self.customer,
                        "parenttype": "Customer", "parentfield": "custom_customer_component_price",
                        "item_group": "All Item Groups", "customer_price": 120,
                        "price_currency": "USD", "effective_from": "2026-01-01"}).db_insert()
        settings = frappe.get_doc("Fleet Billing Settings")
        rules = [r for r in settings.item_type_billing_rules if r.item_type == "GPS Device"]
        if rules:
            frappe.db.set_value("Item Type Billing Rule", rules[0].name, "installation_charge", 1)
        else:
            settings.append("item_type_billing_rules", {"item_type": "GPS Device", "installation_charge": 1}).db_insert()
        frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
        self.vehicle = self.make_vehicle("-VEHICLE")

    def make_vehicle(self, suffix):
        vehicle = self.key + suffix
        frappe.get_doc({"doctype": "Vehicle", "name": vehicle,
                        "license_plate": vehicle, "custom_customer": self.customer}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": vehicle, "parenttype": "Vehicle",
                        "parentfield": "custom_vehicle_item", "item": self.item,
                        "status": "Installed", "is_chargeable": 1,
                        "date_of_installation": "2026-01-15"}).db_insert()
        return vehicle

    def collect(self, vehicles=None):
        return get_vehicle_installation_items(
            self.customer, self.company, "USD", "2026-02-01", json.dumps(vehicles or [self.vehicle])
        )

    def test_multiple_selected_vehicles_use_customer_installation_price(self):
        other = self.make_vehicle("-SECOND")
        rows = self.collect([self.vehicle, other, self.vehicle])
        self.assertEqual({r["custom_vehicle"] for r in rows}, {self.vehicle, other})
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["rate"] == 120 and r["custom_is_installation"] == 1 for r in rows))

    def test_draft_and_submitted_installation_invoices_exclude_items(self):
        for status in (0, 1):
            with self.subTest(status=status):
                name = self.key + "-INV-" + str(status)
                frappe.get_doc({"doctype": "Sales Invoice", "name": name,
                                "customer": self.customer, "company": self.company,
                                "docstatus": status, "is_return": 0}).db_insert()
                frappe.get_doc({"doctype": "Sales Invoice Item", "parent": name,
                                "parenttype": "Sales Invoice", "parentfield": "items",
                                "item_code": self.item, "custom_vehicle": self.vehicle,
                                "custom_is_installation": 1}).db_insert()
                self.assertEqual(self.collect(), [])
                frappe.db.set_value("Sales Invoice", name, "docstatus", 2)
        self.assertEqual(len(self.collect()), 1)

    def test_other_customer_vehicle_is_rejected(self):
        frappe.db.set_value("Vehicle", self.vehicle, "custom_customer", "OTHER-CUSTOMER")
        with self.assertRaises(frappe.ValidationError):
            self.collect()

    def test_nonchargeable_and_future_installations_are_excluded(self):
        filters = {"parent": self.vehicle, "item": self.item}
        frappe.db.set_value("Vehicle Item", filters, "is_chargeable", 0)
        self.assertEqual(self.collect(), [])
        frappe.db.set_value("Vehicle Item", filters, {"is_chargeable": 1, "date_of_installation": "2026-03-01"})
        self.assertEqual(self.collect(), [])

    def test_guest_cannot_fetch_installation_items(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            self.collect()

    def test_customer_change_cannot_keep_another_customers_installation(self):
        order = frappe.get_doc({"doctype": "Sales Order", "customer": "OTHER-CUSTOMER",
                               "items": [{"custom_vehicle": self.vehicle, "custom_is_installation": 1}]})
        with self.assertRaises(frappe.ValidationError):
            validate_vehicle_customer(order)

    def test_vehicle_reference_maps_to_sales_invoice_item(self):
        from frappe.model.mapper import map_doc

        source = frappe.get_doc({"doctype": "Sales Order Item", "item_code": self.item,
                                 "custom_vehicle": self.vehicle, "custom_is_installation": 1})
        target = frappe.new_doc("Sales Invoice Item")
        map_doc(source, target, {})
        self.assertEqual(target.custom_vehicle, self.vehicle)
        self.assertEqual(target.custom_is_installation, 1)

    def test_filter_objects_are_rejected_as_vehicle_names(self):
        with self.assertRaises(frappe.ValidationError):
            get_vehicle_installation_items(
                self.customer, self.company, "USD", "2026-02-01", '[{"name": ["!=", ""]}]'
            )

    def test_installation_rows_populate_billing_configuration(self):
        row = self.collect()[0]
        self.assertEqual(row["custom_original_rate"], 120)
        self.assertEqual(row["custom_final_rate"], row["rate"])
        self.assertEqual(row["custom_billing_decision"], "Chargeable")
        self.assertEqual(row["custom_registration_number"], self.vehicle)
        self.assertEqual(row["custom_included"], 1)
        self.assertEqual(row["custom_waived"], 0)
        self.assertEqual(row["custom_custom_biling_month"], 1)
        self.assertEqual(row["custom_billing_month_label"], "January 2026")
        self.assertEqual(row["custom_billing_month"], "2026-01-01")

    def test_sales_order_has_invoice_billing_configuration_fields(self):
        invoice = frappe.get_file_json(frappe.get_app_path("fleet", "fleet", "custom", "sales_invoice_item.json"))
        order_meta = frappe.get_meta("Sales Order Item")
        for field in invoice["custom_fields"]:
            with self.subTest(field=field["fieldname"]):
                order_field = order_meta.get_field(field["fieldname"])
                self.assertIsNotNone(order_field)
                self.assertEqual(order_field.fieldtype, field["fieldtype"])
                self.assertEqual(order_field.options or "", field.get("options") or "")
                self.assertEqual(order_field.insert_after, field["insert_after"])

    def test_latest_customer_group_price_is_used_on_order_date(self):
        frappe.get_doc({"doctype": "Customer Component Price", "parent": self.customer,
                        "parenttype": "Customer", "parentfield": "custom_customer_component_price",
                        "item_group": "All Item Groups", "customer_price": 175,
                        "price_currency": "USD", "effective_from": "2026-02-01"}).db_insert()
        row = self.collect()[0]
        self.assertEqual(row["rate"], 175)
        self.assertEqual(row["custom_original_rate"], 175)
        self.assertEqual(row["custom_final_rate"], 175)

    def test_zero_customer_group_price_uses_default(self):
        frappe.db.set_value("Customer Component Price", {"parent": self.customer}, {
            "customer_price": 0, "default_price": 90, "default_price_currency": "USD"})
        self.assertEqual(self.collect()[0]["rate"], 90)

    def test_default_installation_price_converts_to_order_currency(self):
        frappe.db.set_value("Company", self.company, "default_currency", "ZMW")
        frappe.db.set_value("Customer Component Price", {"parent": self.customer}, {
            "customer_price": 0, "default_price": 1800, "default_price_currency": "ZMW"})
        frappe.db.set_single_value("Fleet Billing Settings", "usd_to_local", 20)
        self.assertEqual(self.collect()[0]["rate"], 90)

    def test_missing_customer_group_price_is_reported(self):
        frappe.db.set_value("Customer Component Price", {"parent": self.customer}, "effective_to", "2026-01-31")
        with self.assertRaisesRegex(frappe.ValidationError, "Customer Component Price"):
            self.collect()

    def test_customer_group_price_converts_to_order_currency(self):
        frappe.db.set_value("Company", self.company, "default_currency", "ZMW")
        frappe.db.set_value("Customer Component Price", {"parent": self.customer},
                            {"customer_price": 2400, "price_currency": "ZMW"})
        frappe.db.set_single_value("Fleet Billing Settings", "usd_to_local", 20)
        self.assertEqual(self.collect()[0]["rate"], 120)

    def test_zero_customer_price_does_not_require_currency_conversion(self):
        frappe.db.set_value("Customer Component Price", {"parent": self.customer},
                            {"customer_price": 0, "price_currency": None})
        self.assertEqual(self.collect()[0]["rate"], 0)

    def reserve_installation(self, status=0):
        order = frappe.get_doc({"doctype": "Sales Order", "name": self.key + "-ORDER",
                                "customer": self.customer, "company": self.company,
                                "docstatus": status})
        order.db_insert()
        frappe.get_doc({"doctype": "Sales Order Item", "parent": order.name,
                        "parenttype": "Sales Order", "parentfield": "items",
                        "item_code": self.item, "custom_vehicle": self.vehicle,
                        "custom_is_installation": 1, "qty": 1}).db_insert()
        return frappe.get_doc("Sales Order", order.name)

    def test_active_sales_orders_exclude_installation_and_cancellation_releases_it(self):
        order = self.reserve_installation()
        self.assertEqual(self.collect(), [])
        frappe.db.set_value("Sales Order", order.name, "docstatus", 1)
        self.assertEqual(self.collect(), [])
        frappe.db.set_value("Sales Order", order.name, "docstatus", 2)
        self.assertEqual(len(self.collect()), 1)

    def test_current_order_can_refetch_and_validate_its_own_installation(self):
        order = self.reserve_installation()
        rows = get_vehicle_installation_items(
            self.customer, self.company, "USD", "2026-02-01", json.dumps([self.vehicle]),
            sales_order=order.name,
        )
        self.assertEqual(len(rows), 1)
        validate_installation_charges(order)

    def test_server_rejects_installation_reserved_by_another_order(self):
        rows = self.collect()
        self.reserve_installation()
        other = frappe.get_doc({"doctype": "Sales Order", "items": rows})
        with self.assertRaisesRegex(frappe.ValidationError, "another Sales Order"):
            validate_installation_charges(other)

    def test_server_rejects_duplicate_installation_rows_or_quantity(self):
        rows = self.collect()
        order = frappe.get_doc({"doctype": "Sales Order", "items": rows + rows})
        with self.assertRaisesRegex(frappe.ValidationError, "Quantity 1"):
            validate_installation_charges(order)
        order = frappe.get_doc({"doctype": "Sales Order", "items": rows})
        order.items[0].qty = 2
        with self.assertRaisesRegex(frappe.ValidationError, "Quantity 1"):
            validate_installation_charges(order)
