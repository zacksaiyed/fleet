import frappe
from frappe.tests import IntegrationTestCase

from fleet.fleet.doctype.material_transfer.material_transfer import _get_material_transfer_warehouse_config


class TestMaterialTransferCompany(IntegrationTestCase):
    def test_selected_company_controls_store_and_validation(self):
        companies = []
        stores = []
        for index in range(2):
            name = "MT-COMPANY-" + frappe.generate_hash(length=10)
            company = frappe.get_doc({"doctype": "Company", "name": name, "company_name": name, "abbr": frappe.generate_hash(length=5), "default_currency": "USD"})
            company.db_insert()
            warehouse = frappe.get_doc({"doctype": "Warehouse", "name": "Stores - " + company.abbr, "warehouse_name": "Stores", "company": name, "is_group": 0, "disabled": 0})
            warehouse.db_insert()
            companies.append(name)
            stores.append(warehouse.name)
        frappe.db.set_single_value("Global Defaults", "default_company", companies[0])
        for company, store in [(companies[1], stores[0])]:
            self.assertEqual(_get_material_transfer_warehouse_config(company)["store_warehouse"], store)
        duplicate = frappe.get_doc({"doctype": "Warehouse", "name": "OTHER-STORE-" + frappe.generate_hash(length=8), "warehouse_name": "Stores", "company": companies[0], "is_group": 0, "disabled": 0})
        duplicate.db_insert()
        self.assertEqual(_get_material_transfer_warehouse_config()["store_warehouse"], stores[0])
        transfer = frappe.get_doc({"doctype": "Material Transfer", "company": companies[0], "source": stores[0]})
        transfer.before_validate()
        transfer.target = stores[1]
        with self.assertRaisesRegex(frappe.ValidationError, "must belong to Company"):
            transfer.before_validate()
