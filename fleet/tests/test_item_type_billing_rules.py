from datetime import date

import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.custom_py.billing import _collect_all_billing_items
from fleet.custom_py.item_type_billing import is_item_charge_enabled


class TestItemTypeBillingRules(FrappeTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_document_cache, "Fleet Billing Settings", "Fleet Billing Settings")
        self.addCleanup(frappe.db.rollback)
        self.key = "TEST-TYPE-BILLING-" + frappe.generate_hash(length=8)
        company = self.key + "-COMPANY"
        frappe.get_doc({"doctype": "Company", "name": company, "company_name": company,
                        "default_currency": "ZMW"}).db_insert()
        self.brand = self.key + "-BRAND"
        frappe.get_doc({"doctype": "Brand", "name": self.brand, "brand": self.brand,
                        "custom_billing_price": 100, "custom_price_currency": "USD"}).db_insert()
        self.customer = self.key + "-CUSTOMER"
        frappe.get_doc({"doctype": "Customer", "name": self.customer, "customer_name": self.customer,
                        "custom_billing_company": company, "custom_billing_currency": "USD",
                        "custom_usd_0": 20, "custom_usd_1": 10,
                        "custom_installation_cutoff_day": 15, "custom_active_satus_cutoff_day": 15}).db_insert()
        self.vehicle = self.key + "-VEHICLE"
        frappe.get_doc({"doctype": "Vehicle", "name": self.vehicle, "custom_customer": self.customer}).db_insert()
        self.dashcam = self.make_item("Dashcam")
        sim = self.make_item("SIM", chargeable=0)
        frappe.db.set_value("Item", sim, "custom_sim_type", "Local")
        frappe.get_doc({"doctype": "Vehicle Activity Details", "vehicle": self.vehicle,
                        "customer": self.customer, "item": sim, "gps_item": self.dashcam, "last_activity_date": "2026-01-20"}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Classification Log", "vehicle": self.vehicle,
                        "customer": self.customer, "month": "2026-01-01", "classification_type": "Local"}).db_insert()

    def make_item(self, item_type, chargeable=1):
        if not frappe.db.exists("Item Group", item_type):
            frappe.get_doc({"doctype": "Item Group", "name": item_type,
                            "item_group_name": item_type, "is_group": 0}).db_insert()
        frappe.get_doc({"doctype": "Customer Component Price", "parent": self.customer,
                        "parenttype": "Customer", "parentfield": "custom_customer_component_price",
                        "item_group": item_type, "customer_price": 100, "price_currency": "USD",
                        "effective_from": "2025-12-01"}).db_insert()
        item = self.key + "-" + item_type
        frappe.get_doc({"doctype": "Item", "name": item, "item_code": item,
                        "item_name": item, "brand": self.brand, "item_group": item_type, "custom_item_type": item_type}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": self.vehicle, "parenttype": "Vehicle",
                        "parentfield": "custom_vehicle_item", "item": item, "item_type": item_type,
                        "status": "Installed", "date_of_installation": "2025-12-01", "date": "2025-12-01",
                        "is_chargeable": chargeable, "billed": 0, "subscription_billed": 0}).db_insert()
        if item_type != "SIM" and frappe.db.exists("Item", self.key + "-SIM"):
            frappe.get_doc({"doctype": "Vehicle Activity Details", "vehicle": self.vehicle,
                            "customer": self.customer, "item": self.key + "-SIM", "gps_item": item,
                            "last_activity_date": "2026-01-20"}).db_insert()
        return item

    def set_rule(self, item_type, installation, subscription):
        frappe.db.set_value("Item Group", item_type, {
            "custom_is_installation": installation, "custom_is_subscription": subscription})
        settings = frappe.get_doc("Fleet Billing Settings")
        row = next((row for row in settings.item_type_billing_rules if row.item_type.casefold() == item_type.casefold()), None)
        if not row:
            row = settings.append("item_type_billing_rules", {"item_type": item_type})
        row.installation_charge = installation
        row.subscription_charge = subscription
        settings.save(ignore_permissions=True)
        frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")

    def collect(self):
        vehicle = frappe.get_doc("Vehicle", self.vehicle)
        customer = frappe.get_doc("Customer", self.customer)
        rows = _collect_all_billing_items(
            [vehicle], {self.vehicle: vehicle}, {self.customer: customer}, customer, None,
            [{"year": 2026, "month": 1, "label": "January 2026"}],
            date(2026, 1, 1), date(2026, 1, 31), False, False, False, 20,
        )
        return [row["invoice_item"] for row in rows]

    def test_partial_subscription_overlap_displays_validation_error(self):
        self.set_rule("Dashcam", 0, 1)
        customer = frappe.get_doc("Customer", self.customer)
        invoice = frappe.get_doc({
            "doctype": "Sales Invoice", "name": self.key + "-DRAFT", "docstatus": 0,
            "company": customer.custom_billing_company, "customer": self.customer,
            "custom_billing_start_date": "2026-01-10", "custom_billing_end_date": "2026-01-15",
        })
        invoice.db_insert()
        invoice.append("items", {
            "item_code": self.dashcam, "custom_is_subscription": 1, "custom_vehicle": self.vehicle,
        }).db_insert()
        with self.assertRaisesRegex(frappe.ValidationError, "partially overlaps an existing invoice"):
            self.collect()

    def test_dashcam_installation_and_subscription_switches_are_independent(self):
        for installation, subscription in ((1, 1), (0, 1), (1, 0), (0, 0)):
            with self.subTest(installation=installation, subscription=subscription):
                self.set_rule("Dashcam", installation, subscription)
                rows = self.collect()
                self.assertEqual(sum(bool(row.get("custom_is_installation")) for row in rows), installation)
                self.assertEqual(sum(bool(row.get("custom_is_subscription")) for row in rows), subscription)
                for row in rows:
                    if not row.get("custom_is_installation") and not row.get("custom_is_subscription"):
                        self.assertEqual(row["custom_final_rate"], 0)
                        continue
                    self.assertEqual(row["item_code"], self.dashcam)
                    self.assertEqual(row["custom_final_rate"], 10 if row.get("custom_is_subscription") else 100)

    def test_future_item_type_can_be_enabled_without_code_changes(self):
        item_type = self.key + "-FUTURE"
        frappe.get_doc({"doctype": "Item Group", "name": item_type, "item_group_name": item_type,
                        "parent_item_group": "All Item Groups", "is_group": 0}).db_insert()
        item = self.make_item(item_type)
        self.assertFalse(is_item_charge_enabled(item, "subscription"))
        self.set_rule("Dashcam", 0, 0)
        self.set_rule(item_type, 0, 1)
        rows = [row for row in self.collect() if row["item_code"] == item]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_code"], item)
        self.assertEqual(rows[0]["custom_final_rate"], 10)

    def test_duplicate_item_type_rules_are_rejected(self):
        self.set_rule("Dashcam", 1, 1)
        settings = frappe.get_doc("Fleet Billing Settings")
        settings.append("item_type_billing_rules", {"item_type": settings.item_type_billing_rules[0].item_type})
        with self.assertRaisesRegex(frappe.ValidationError, "more than once"):
            settings.save(ignore_permissions=True)

    def test_charge_flags_are_fetched_from_item_group_on_save(self):
        self.set_rule("Dashcam", 1, 0)
        settings = frappe.get_doc("Fleet Billing Settings")
        row = next(row for row in settings.item_type_billing_rules if row.item_type == "Dashcam")
        row.installation_charge = 0
        row.subscription_charge = 1
        settings.save(ignore_permissions=True)
        self.assertEqual(row.installation_charge, 1)
        self.assertEqual(row.subscription_charge, 0)

    def test_dashcam_installation_and_subscription_share_a_separate_invoice_group(self):
        from fleet.custom_py.billing import _group_billing_items

        gps = self.make_item("GPS Device")
        self.set_rule("GPS Device", 1, 1)
        self.set_rule("Dashcam", 1, 1)
        rows = self.collect()
        collected = [{"v_customer_id": self.customer, "v_branch": "Lusaka", "tpin": None,
            "inv_currency_mode": "USD", "inv_currency": "USD", "inv_vehicle_group": "Local",
            "vehicle_classification": "LOCAL", "invoice_item": row} for row in rows]
        for mode in ("Per Customer", "Per Branch"):
            groups = list(_group_billing_items(collected, {self.customer: mode}).values())
            self.assertEqual(len(groups), 2)
            self.assertIn(gps, {row["item_code"] for row in groups[0]["items"]})
            self.assertEqual({row["item_code"] for row in groups[1]["items"]}, {self.dashcam})
            for group in groups:
                codes = {row["item_code"] for row in group["items"]}
                self.assertIn(codes, ({gps}, {self.dashcam}))
                self.assertTrue(any(row.get("custom_is_installation") for row in group["items"]))
                self.assertTrue(any(row.get("custom_is_subscription") for row in group["items"]))
                self.assertEqual(group["branch"], "Lusaka" if mode == "Per Branch" else None)

    def test_dashcam_without_gps_keeps_other_installation_items_in_one_invoice(self):
        from fleet.custom_py.billing import _group_billing_items

        additional = self.make_item("Additional Charges")
        self.set_rule("Additional Charges", 1, 0)
        self.set_rule("Dashcam", 1, 1)
        frappe.db.set_value("Customer", self.customer, "custom_billing_currency", "BOTH")
        frappe.db.set_single_value("Fleet Billing Settings", "usd_to_local", 20)
        for sim_type, expected_class in (("Local", "LOCAL"), ("IOT", "CB")):
            frappe.db.set_value("Item", self.key + "-SIM", {
                "custom_sim_type": sim_type, "custom_linked_device": "Dashcam" if sim_type == "IOT" else None})
            frappe.clear_document_cache("Item", self.key + "-SIM")
            vehicle = frappe.get_doc("Vehicle", self.vehicle)
            customer = frappe.get_doc("Customer", self.customer)
            collected = _collect_all_billing_items(
                [vehicle], {self.vehicle: vehicle}, {self.customer: customer}, customer, None,
                [{"year": 2026, "month": 1, "label": "January 2026"}],
                date(2026, 1, 1), date(2026, 1, 31), False, False, False, 20)
            groups = list(_group_billing_items(collected, {self.customer: "Per Customer"}).values())
            self.assertEqual(len(groups), 1)
            items = groups[0]["items"]
            self.assertTrue(any(row["item_code"] == additional and row.get("custom_is_installation") for row in items))
            self.assertTrue(any(row["item_code"] == self.dashcam and row.get("custom_is_installation") for row in items))
            self.assertTrue(any(row["item_code"] == self.dashcam and row.get("custom_is_subscription") for row in items))
            self.assertEqual({row["custom_vehicle_type"] for row in items}, {expected_class})

    def test_linked_iot_only_classifies_and_bills_its_device_group_as_cb(self):
        from fleet.custom_py.device_sim import get_device_classification
        from fleet.custom_py.gps_activity_import import resolve_activity_sim

        gps = self.make_item("GPS Device")
        self.set_rule("GPS Device", 0, 1)
        self.set_rule("Dashcam", 0, 1)
        self.assertEqual(get_device_classification(self.vehicle, "GPS Device", "2026-01-01"), "LOCAL")
        self.assertEqual(get_device_classification(self.vehicle, "Dashcam", "2026-01-01"), "LOCAL")
        iot = self.key + "-IOT-CAMERA"
        frappe.get_doc({"doctype": "Item", "name": iot, "item_code": iot,
            "item_name": iot, "custom_item_type": "SIM", "custom_sim_type": "IOT",
            "custom_linked_device": "Dashcam"}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": self.vehicle, "parenttype": "Vehicle",
            "parentfield": "custom_vehicle_item", "item": iot, "item_type": "SIM",
            "status": "Installed", "date_of_installation": "2025-12-01"}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Activity Details", "vehicle": self.vehicle,
            "customer": self.customer, "item": iot, "gps_item": self.dashcam,
            "last_activity_date": "2026-01-20"}).db_insert()
        self.assertEqual(get_device_classification(self.vehicle, "GPS Device", "2026-01-01"), "LOCAL")
        self.assertEqual(get_device_classification(self.vehicle, "Dashcam", "2026-01-01"), "CB")
        self.assertEqual(resolve_activity_sim(self.vehicle, gps, "2026-01-20"), self.key + "-SIM")
        self.assertEqual(resolve_activity_sim(self.vehicle, self.dashcam, "2026-01-20"), iot)
        items = {row["item_code"]: row for row in self.collect() if row.get("custom_is_subscription")}
        self.assertEqual(items[gps]["custom_rate_code"], "USD1")
        self.assertEqual(items[self.dashcam]["custom_rate_code"], "USD0")
        self.assertEqual(items[gps]["custom_final_rate"], 10)
        self.assertEqual(items[self.dashcam]["custom_final_rate"], 20)
        from fleet.custom_py.billing import _group_billing_items

        collected = [{"v_customer_id": self.customer, "v_branch": None, "tpin": None,
                      "inv_currency_mode": "USD", "inv_currency": "USD", "inv_vehicle_group": None,
                      "vehicle_classification": row.get("custom_vehicle_type"),
                      "billing_date": "2026-01-31", "invoice_item": row} for row in self.collect()]
        groups = _group_billing_items(collected, {self.customer: "Per Customer"})
        camera = next(group for key, group in groups.items() if key[-1] == "DASHCAM")
        self.assertNotIn(iot, {row["item_code"] for row in camera["items"]})
        self.assertNotIn(gps, {row["item_code"] for row in camera["items"]})
        from fleet.custom_py.vehicle_billing_report import get_report

        exported = {row[3]: row for row in get_report(customer=self.customer)["vehicles"]}
        self.assertEqual(exported[gps][4], "Local")
        self.assertEqual(exported[self.dashcam][4], "CB")
        self.assertEqual(exported[gps][7], "GPS Device")
        self.assertEqual(exported[self.dashcam][7], "Dashcam")
        importer = frappe.get_doc({"doctype": "Vehicle Activities", "customer": self.customer})
        headers = ["Vehicle", "Item Code", "Item Type", "Last Activity Date"]
        mapping, missing = importer._get_field_map([header.lower() for header in headers])
        self.assertFalse(missing)
        for device, kind, sim in ((gps, "GPS Device", self.key + "-SIM"), (self.dashcam, "Dashcam", iot)):
            parsed = importer._validate_activity_row(dict(zip([header.lower() for header in headers],
                [self.vehicle, device, kind, "2026-01-20"])), mapping, 2)
            self.assertFalse(parsed.get("error"), parsed)
            self.assertEqual(parsed["activity"]["item"], sim)
            self.assertEqual(parsed["activity"]["gps_item"], device)
        frappe.db.set_value("Item", iot, "custom_linked_device", "GPS Device")
        frappe.clear_document_cache("Item", iot)
        self.assertEqual(get_device_classification(self.vehicle, "GPS Device", "2026-01-01"), "CB")
        self.assertEqual(get_device_classification(self.vehicle, "Dashcam", "2026-01-01"), "LOCAL")
        second = iot + "-SECOND"
        frappe.get_doc({"doctype": "Item", "name": second, "item_code": second,
            "item_name": second, "custom_item_type": "SIM", "custom_sim_type": "IOT",
            "custom_linked_device": "Dashcam"}).db_insert()
        frappe.get_doc({"doctype": "Vehicle Item", "parent": self.vehicle, "parenttype": "Vehicle",
            "parentfield": "custom_vehicle_item", "item": second, "item_type": "SIM",
            "status": "Installed", "date_of_installation": "2025-12-01"}).db_insert()
        self.assertEqual(get_device_classification(self.vehicle, "GPS Device", "2026-01-01"), "CB")
        self.assertEqual(get_device_classification(self.vehicle, "Dashcam", "2026-01-01"), "CB")
        self.assertEqual(resolve_activity_sim(self.vehicle, gps, "2026-01-20"), iot)
        self.assertEqual(resolve_activity_sim(self.vehicle, self.dashcam, "2026-01-20"), second)

    def test_sim_installation_row_has_zero_price_despite_brand_rate(self):
        sim = self.key + "-SIM"
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": sim}, "is_chargeable", 1)
        self.set_rule("SIM", 1, 0)
        rows = [row for row in self.collect() if row["item_code"] == sim]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["custom_is_installation"], 1)
        self.assertEqual(rows[0]["custom_original_rate"], 0)
        self.assertEqual(rows[0]["custom_final_rate"], 0)

    def test_items_without_enabled_charges_are_not_added(self):
        self.set_rule("Dashcam", 0, 0)
        self.set_rule("SIM", 0, 0)
        self.assertEqual(self.collect(), [])

    def test_unchargeable_installation_is_not_added_as_zero_row(self):
        self.set_rule("Dashcam", 1, 0)
        frappe.db.set_value("Vehicle Item", {"parent": self.vehicle, "item": self.dashcam},
                            "is_chargeable", 0)
        self.assertEqual(self.collect(), [])

    def test_checked_cycle_splits_year_into_six_month_invoices(self):
        from fleet.custom_py.billing import _split_invoice_cycles
        self.assertEqual(_split_invoice_cycles("2027-01-01", "2027-12-31", 6), [
            (date(2027, 1, 1), date(2027, 6, 30)),
            (date(2027, 7, 1), date(2027, 12, 31)),
        ])
        self.assertEqual(_split_invoice_cycles("2027-01-01", "2027-08-31", 6)[1],
                         (date(2027, 7, 1), date(2027, 8, 31)))

    def test_august_cycle_ends_in_december_and_next_cycle_starts_january(self):
        from fleet.custom_py.billing import _calendar_cycle_end, _split_invoice_cycles
        self.assertEqual(_calendar_cycle_end("2026-08-15", 6), date(2026, 12, 31))
        self.assertEqual(_split_invoice_cycles("2026-08-15", "2027-06-30", 6), [
            (date(2026, 8, 15), date(2026, 12, 31)),
            (date(2027, 1, 1), date(2027, 6, 30)),
        ])
        self.assertEqual(_calendar_cycle_end("2026-02-10", 3), date(2026, 3, 31))

    def test_next_cycle_uses_uploaded_january_activity(self):
        from fleet.custom_py.billing import _next_activity_billing_cycle
        customer = frappe.get_doc("Customer", self.customer)
        customer.custom_invoice_frequency_months = 6
        vehicle = frappe.get_doc("Vehicle", self.vehicle)
        self.assertIsNone(_next_activity_billing_cycle([vehicle], date(2026, 12, 31), customer))
        frappe.get_doc({"doctype": "Vehicle Activity Details", "customer": self.customer,
                        "vehicle": self.vehicle, "item": self.key + "-SIM",
                        "last_activity_date": "2027-01-20"}).db_insert()
        self.assertEqual(_next_activity_billing_cycle([vehicle], date(2026, 12, 31), customer),
                         (date(2027, 1, 1), date(2027, 6, 30)))

    def test_generated_invoice_taxes_start_empty(self):
        from fleet.custom_py.billing import _prepare_generated_invoice_taxes
        invoice = frappe.new_doc("Sales Invoice")
        invoice.company = frappe.get_doc("Customer", self.customer).custom_billing_company
        invoice.currency = "ZMW"
        invoice.conversion_rate = 1
        invoice.append("items", {"item_code": self.dashcam, "qty": 1, "rate": 100})
        invoice.taxes_and_charges = "Default Tax Template"
        invoice.append("taxes", {"charge_type": "On Net Total", "rate": 16, "description": "VAT"})
        _prepare_generated_invoice_taxes(invoice)
        self.assertTrue(invoice.flags.dont_auto_add_taxes)
        self.assertIsNone(invoice.taxes_and_charges)
        self.assertEqual(invoice.taxes, [])
        self.assertEqual(invoice.grand_total, 100)
