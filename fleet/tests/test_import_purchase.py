import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, today

from fleet.api.import_purchase import create_purchase_entry, get_purchase_context, prepare_purchase_entry


class TestImportPurchase(IntegrationTestCase):
    def setUp(self):
        previous = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous)
        self.addCleanup(frappe.db.rollback)
        self.key = "TEST-IMPORT-PI-" + frappe.generate_hash(length=8)
        self.company = "Track and Trace"
        self.group = frappe.get_doc({"doctype": "Item Group", "item_group_name": self.key,
                                     "parent_item_group": "All Item Groups", "is_group": 0}).insert().name
        self.service = frappe.get_doc({
            "doctype": "Item", "item_code": self.group + " Service", "item_name": self.group + " Service",
            "item_group": self.group, "custom_item_type": "Services", "stock_uom": "Nos",
            "is_stock_item": 0, "is_purchase_item": 1, "is_sales_item": 1,
            "include_item_in_manufacturing": 0,
        }).insert()
        self.supplier = frappe.get_doc({"doctype": "Supplier", "supplier_name": self.key,
                                       "supplier_type": "Company", "supplier_group": "Services",
                                       "country": "Zambia"}).insert().name
        self.source = frappe.get_doc({"doctype": "Data Import", "reference_doctype": "Item",
                                      "import_type": "Insert New Records", "custom_item_type": self.group}).insert()
        self._attach_file(f'Item Code,Item Name\n{self.key}-A,Alpha\n\n{self.key}-B,Beta\n')

    def _attach_file(self, content):
        file = frappe.get_doc({"doctype": "File", "file_name": self.key + frappe.generate_hash(length=4) + ".csv",
                               "is_private": 1, "content": content,
                               "attached_to_doctype": "Data Import", "attached_to_name": self.source.name}).save()
        path = file.get_full_path()
        from pathlib import Path
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))
        self.source.import_file = file.file_url
        self.source.save()

    def create(self, **overrides):
        context = get_purchase_context(self.source.name, company=self.company, supplier=self.supplier)
        args = {
            "data_import": self.source.name, "company": self.company, "supplier": self.supplier,
            "posting_date": today(), "rate": 125.5, "expected_qty": 2,
            "credit_to": context["credit_to"], "expense_account": context["expense_account"],
            "cost_center": context["cost_center"], "bill_no": self.key, "bill_date": today(),
        }
        args.update(overrides)
        return create_purchase_entry(**args)

    def test_context_counts_item_records_and_selects_group_service(self):
        context = get_purchase_context(self.source.name, company=self.company)
        self.assertEqual(context["qty"], 2)
        self.assertEqual(context["item_code"], self.service.name)
        self.assertEqual(context["currency"], "ZMW")

    def test_creates_linked_draft_with_server_quantity_and_price(self):
        result = self.create()
        invoice = frappe.get_doc("Purchase Invoice", result["name"])
        self.assertEqual(invoice.docstatus, 0)
        self.assertEqual(invoice.update_stock, 0)
        self.assertEqual(invoice.supplier, self.supplier)
        self.assertEqual(getdate(invoice.posting_date), getdate(today()))
        self.assertEqual((invoice.items[0].item_code, invoice.items[0].qty, invoice.items[0].rate,
                          invoice.items[0].amount), (self.service.name, 2, 125.5, 251))
        self.assertEqual(frappe.db.get_value("Data Import", self.source.name, "custom_purchase_invoice"), invoice.name)
        self.assertFalse(frappe.db.exists("GL Entry", {"voucher_type": "Purchase Invoice", "voucher_no": invoice.name}))

    def test_repeated_request_reuses_existing_invoice(self):
        first = self.create()
        second = self.create(rate=999)
        self.assertEqual(first["name"], second["name"])
        self.assertTrue(second["existing"])
        self.assertEqual(frappe.db.get_value("Purchase Invoice Item", {"parent": first["name"]}, "rate"), 125.5)

    def test_rejects_negative_and_non_finite_price(self):
        for rate in (-1, float("inf"), float("nan")):
            with self.subTest(rate=rate), self.assertRaises(frappe.ValidationError):
                self.create(rate=rate)
        self.assertFalse(frappe.db.get_value("Data Import", self.source.name, "custom_purchase_invoice"))

    def test_rejects_changed_quantity(self):
        self._attach_file(f'Item Code,Item Name\n{self.key}-A,Alpha\n{self.key}-B,Beta\n{self.key}-C,Gamma\n')
        with self.assertRaisesRegex(frappe.ValidationError, "quantity has changed"):
            self.create()

    def test_rejects_update_imports(self):
        self.source.import_type = "Update Existing Records"
        self.source.db_update()
        with self.assertRaisesRegex(frappe.ValidationError, "only for new Item imports"):
            get_purchase_context(self.source.name, company=self.company)

    def test_missing_service_and_wrong_item_type_are_rejected(self):
        self.service.is_purchase_item = 0
        self.service.save()
        with self.assertRaisesRegex(frappe.ValidationError, "purchase-enabled service"):
            get_purchase_context(self.source.name, company=self.company)

    def test_missing_service_is_created_once_for_the_selected_group(self):
        frappe.delete_doc("Item", self.service.name)
        first = get_purchase_context(self.source.name, company=self.company)
        second = get_purchase_context(self.source.name, company=self.company)
        self.assertEqual(first["item_code"], self.group + " Service")
        self.assertEqual(second["item_code"], first["item_code"])
        item = frappe.get_doc("Item", first["item_code"])
        self.assertEqual(item.item_group, self.group)
        self.assertEqual(item.custom_item_type, "Services")
        self.assertFalse(item.is_stock_item)
        self.assertTrue(item.is_purchase_item)
        self.assertEqual(first["qty"], 2)
        self.assertEqual(frappe.db.count("Item", {"item_group": self.group,
            "custom_item_type": "Services"}), 1)

    def test_guest_cannot_create_invoice(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            get_purchase_context(self.source.name, company=self.company)

    def test_xlsx_rows_and_zero_unit_price(self):
        from io import BytesIO
        from openpyxl import Workbook
        from pathlib import Path

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Item Code", "Item Name"])
        sheet.append([self.key + "-A", "Alpha"])
        sheet.append([None, None])
        sheet.append([self.key + "-B", "Beta"])
        content = BytesIO()
        workbook.save(content)
        file = frappe.get_doc({"doctype": "File", "file_name": self.key + ".xlsx", "is_private": 1,
                               "content": content.getvalue(), "attached_to_doctype": "Data Import",
                               "attached_to_name": self.source.name}).save()
        path = file.get_full_path()
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))
        self.source.import_file = file.file_url
        self.source.save()
        context = get_purchase_context(self.source.name, company=self.company)
        self.assertEqual(context["qty"], 2)
        result = self.create(rate=0)
        self.assertEqual(frappe.db.get_value("Purchase Invoice Item", {"parent": result["name"]},
                                          ["qty", "rate", "amount"]), (2, 0, 0))

    def test_requires_uploaded_file_before_purchase_entry(self):
        self.source.import_file = None
        self.source.save()
        with self.assertRaisesRegex(frappe.ValidationError, "Upload a CSV or Excel file"):
            get_purchase_context(self.source.name, company=self.company)

    def test_prepare_opens_unsaved_invoice_without_accounting_inputs(self):
        before = frappe.db.count("Purchase Invoice")
        result = prepare_purchase_entry(
            self.source.name, self.company, self.supplier, today(), 125, 2,
        )
        self.assertEqual(result["item"]["item_code"], self.service.name)
        self.assertEqual((result["item"]["qty"], result["item"]["amount"]), (2, 250))
        self.assertEqual(result["defaults"]["supplier"], self.supplier)
        self.assertNotIn("credit_to", result["defaults"])
        self.assertNotIn("expense_account", result["item"])
        self.assertEqual(frappe.db.count("Purchase Invoice"), before)
