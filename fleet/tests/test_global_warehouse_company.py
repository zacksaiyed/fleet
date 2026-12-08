import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.item_warehouse import update_item_warehouse
from fleet.custom_py.warehouse_company import global_stock_company
from fleet.fleet.doctype.job.job import Job


class TestGlobalWarehouseCompany(IntegrationTestCase):
    def test_customer_and_technician_resolve_only_global_company(self):
        company = global_stock_company()
        other = frappe.db.get_value("Company", {"name": ["!=", company]}, "name")
        if not other:
            self.skipTest("Requires two companies")
        key = "WH-TEST-" + frappe.generate_hash(length=10)
        names = []
        for comp in [other, company]:
            row = frappe.get_doc({"doctype": "Warehouse", "name": key + comp, "warehouse_name": key, "company": comp, "custom_employee": key, "custom_customer_name": key, "is_group": 0, "disabled": 0})
            row.db_insert()
            names.append(row.name)
        job = Job({"doctype": "Job", "assigned_technician": key, "customer": key})
        job._fetch_technician_warehouse()
        job._fetch_customer_warehouse()
        self.assertEqual(job.technician_warehouse, names[1])
        self.assertEqual(job.customer_warehouse, names[1])
        with self.assertRaisesRegex(frappe.ValidationError, "Global Default Company"):
            update_item_warehouse("unused", names[0])
