import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt


class TestJobStockMovement(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous)
        suffix = frappe.generate_hash(length=8)
        self.company = frappe.get_doc({
            "doctype": "Company", "company_name": "Job Stock " + suffix, "abbr": suffix,
            "country": "United States", "default_currency": "USD",
            "create_chart_of_accounts_based_on": "Standard Template", "chart_of_accounts": "Standard",
        }).insert()
        frappe.db.set_single_value("Global Defaults", "default_company", self.company.name)
        self.source = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": "Technician " + suffix,
                                      "company": self.company.name, "warehouse_type": "Technician"}).insert().name
        self.target = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": "Customer " + suffix,
                                      "company": self.company.name, "warehouse_type": "Customer"}).insert().name
        self.item = self.make_item()

    def make_item(self):
        name = "JOB-STOCK-" + frappe.generate_hash(length=10)
        # Insert an isolated stock item without running unrelated item auto-generation.
        doc = frappe.get_doc({"doctype": "Item", "name": name, "item_code": name, "item_name": name,
                              "item_group": "All Item Groups", "stock_uom": "Nos", "is_stock_item": 1})
        doc.db_insert()
        return name

    def receipt(self, warehouse, qty=1):
        doc = frappe.get_doc({"doctype": "Stock Entry", "company": self.company.name,
                              "stock_entry_type": "Material Receipt", "items": [{
                                  "item_code": self.item, "qty": qty, "t_warehouse": warehouse,
                                  "basic_rate": 10,
                              }]})
        doc.insert()
        doc.submit()

    def job(self, items=None):
        doc = frappe.get_doc({"doctype": "Job", "name": "JOB-STOCK-" + frappe.generate_hash(length=10),
                              "title": "Stock movement test", "task_type": "Accessory", "status": "In Review",
                              "technician_warehouse": self.source, "customer_warehouse": self.target})
        doc.db_insert()
        for item in items or [self.item]:
            doc.append("item_installed_removed", {"item": item, "installed_or_removed": "Installed"}).db_insert()
        return doc

    def qty(self, warehouse):
        return flt(frappe.db.get_value("Bin", {"item_code": self.item, "warehouse": warehouse}, "actual_qty"))

    def set_support_user(self):
        user = "job-support-" + frappe.generate_hash(length=8) + "@example.com"
        frappe.get_doc({"doctype": "User", "name": user, "email": user, "first_name": "Job Support",
                        "enabled": 1, "user_type": "System User"}).db_insert()
        frappe.get_doc({"doctype": "Has Role", "parent": user, "parenttype": "User",
                        "parentfield": "roles", "role": "Support Team"}).db_insert()
        frappe.clear_cache(user=user)
        frappe.set_user(user)
    def test_missing_stock_blocks_without_label_or_stock_entry(self):
        doc = self.job()
        with self.assertRaisesRegex(frappe.ValidationError, "Cannot complete Job"):
            doc._create_stock_entries()
        self.assertEqual(frappe.db.get_value("Job", doc.name, "status"), "In Review")
        self.assertFalse(frappe.db.get_value("Item", self.item, "custom_current_warehouse"))
        self.assertFalse(frappe.db.exists("Stock Entry", {"custom_job": doc.name}))

    def test_existing_customer_stock_skips_duplicate_transfer(self):
        self.receipt(self.target)
        doc = self.job()
        self.assertTrue(doc._create_stock_entries())
        self.assertEqual(self.qty(self.target), 1)
        self.assertEqual(frappe.db.get_value("Item", self.item, "custom_current_warehouse"), self.target)
        self.assertFalse(frappe.db.exists("Stock Entry", {"custom_job": doc.name}))

    def test_technician_stock_moves_once_with_submitted_entry(self):
        self.receipt(self.source)
        doc = self.job()
        doc.status = "Completed"
        frappe.db.set_value("Job", doc.name, "status", "Completed")
        self.set_support_user()
        self.assertTrue(doc._create_stock_entries())
        transfer = frappe.get_doc("Material Transfer", {"job": doc.name})
        self.assertEqual(transfer.workflow_state, "Approved")
        self.assertEqual(transfer.purpose, "Technician to Customer")
        self.assertEqual((transfer.source, transfer.target), (self.source, self.target))
        self.assertTrue(transfer.stock_entry)
        self.assertEqual((self.qty(self.source), self.qty(self.target)), (0, 1))
        self.assertEqual(frappe.db.count("Stock Entry", {"custom_job": doc.name, "docstatus": 1}), 1)
        self.assertFalse(doc._create_stock_entries())
        self.assertEqual(self.qty(self.target), 1)

    def test_missing_second_item_does_not_update_first_item_label(self):
        self.receipt(self.target)
        doc = self.job([self.item, self.make_item()])
        with self.assertRaises(frappe.ValidationError):
            doc._create_stock_entries()
        self.assertFalse(frappe.db.get_value("Item", self.item, "custom_current_warehouse"))

    def test_fractional_stock_is_not_enough_for_one_item(self):
        unit = frappe.get_doc({"doctype": "UOM", "uom_name": "Fraction " + frappe.generate_hash(length=8),
                               "must_be_whole_number": 0}).insert()
        frappe.db.set_value("Item", self.item, "stock_uom", unit.name)
        self.receipt(self.source, qty=0.5)
        with self.assertRaises(frappe.ValidationError):
            self.job()._create_stock_entries()

    def test_support_cannot_auto_approve_for_incomplete_job(self):
        from fleet.patches.allow_completed_job_material_transfer import execute

        count = frappe.db.count("Workflow Transition", {"parent": "Material Transfer Workflow"})
        execute()
        execute()
        self.assertEqual(frappe.db.count("Workflow Transition", {"parent": "Material Transfer Workflow"}), count)
        self.receipt(self.source)
        doc = self.job()
        self.set_support_user()
        with self.assertRaises(frappe.ValidationError):
            doc._create_stock_entries()
        self.assertFalse(frappe.db.exists("Stock Entry", {"custom_job": doc.name}))
        self.assertEqual((self.qty(self.source), self.qty(self.target)), (1, 0))

    def test_accessory_transfer_moves_only_the_selected_serials(self):
        from fleet.custom_py.accessory_units import moving_job

        frappe.db.set_single_value("Stock Settings", "enable_serial_and_batch_no_for_item", 1)
        if not frappe.db.exists("Item Group", "Panic Button"):
            frappe.get_doc({
                "doctype": "Item Group", "item_group_name": "Panic Button",
                "parent_item_group": "All Item Groups", "is_group": 0,
            }).insert()
        code = "PB-TEST-" + frappe.generate_hash(length=8)
        item = frappe.get_doc({
            "doctype": "Item", "item_code": code, "item_name": code,
            "stock_uom": "Nos", "item_group": "Panic Button", "custom_item_type": "Panic Button",
        }).insert()
        self.item = item.name
        self.assertEqual(item.serial_no_series, "PB_.#####")
        self.receipt(self.source, qty=3)
        serials = frappe.get_all("Serial No", filters={"item_code": self.item, "warehouse": self.source},
                                 pluck="name", order_by="name")
        self.assertEqual(len(serials), 3)
        for number in serials:
            self.assertRegex(number, r"^PB_[0-9]{5,}$")
        job = self.job([self.item, self.item])
        for row, number in zip(job.item_installed_removed, serials[1:], strict=True):
            row.db_set("serial_no", number)
        job.db_set("status", "Completed")
        token = moving_job.set(job.name)
        try:
            self.assertTrue(job._create_stock_entries())
            self.assertFalse(job._create_stock_entries())
        finally:
            moving_job.reset(token)
        self.assertEqual((self.qty(self.source), self.qty(self.target)), (1, 2))
        self.assertEqual(frappe.db.get_value("Serial No", serials[0], "warehouse"), self.source)
        self.assertCountEqual(frappe.get_all("Serial No", filters={"item_code": self.item,
                              "warehouse": self.target}, pluck="name"), serials[1:])
        entry = frappe.get_doc("Stock Entry", {"custom_job": job.name, "docstatus": 1})
        self.assertEqual(len(entry.items), 2)
        self.assertTrue(all(r.qty == 1 and r.serial_and_batch_bundle for r in entry.items))
        self.assertFalse(frappe.db.get_value("Item", self.item, "custom_is_locked"))
        self.assertFalse(frappe.db.get_value("Item", self.item, "custom_current_warehouse"))
