import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, today

from fleet.api.billing import WHITE_COMPANY, _create_sales_invoice_from_group


class TestManualInvoiceVAT(IntegrationTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        suffix = frappe.generate_hash(length=8)
        self.company = frappe.get_doc({
            "doctype": "Company", "company_name": "Manual VAT " + suffix,
            "abbr": suffix, "country": "United States", "default_currency": "USD",
            "create_chart_of_accounts_based_on": "Standard Template", "chart_of_accounts": "Standard",
        }).insert()
        parent = frappe.db.get_value("Account", {"company": self.company.name, "root_type": "Liability", "is_group": 1}, "name")
        self.tax_account = frappe.get_doc({
            "doctype": "Account", "account_name": "Manual VAT", "company": self.company.name,
            "parent_account": parent, "account_type": "Tax",
        }).insert()
        frappe.get_doc({
            "doctype": "Sales Taxes and Charges Template", "title": "Default VAT " + suffix,
            "company": self.company.name, "is_default": 1,
            "taxes": [{"charge_type": "On Net Total", "account_head": self.tax_account.name,
                       "rate": 16, "description": "VAT"}],
        }).insert()
        self.company.db_set("custom_vat_account", self.tax_account.name)
        frappe.db.set_single_value("Fleet Billing Settings", "default_vat_rate", 16)
        self.customer = frappe.get_doc({
            "doctype": "Customer", "name": "MANUAL-VAT-" + suffix, "customer_name": "Manual VAT Test",
            "customer_type": "Company", "customer_group": "All Customer Groups", "territory": "All Territories",
            "custom_customer_classification": WHITE_COMPANY, "custom_vat_applicable": 1,
        })
        self.customer.db_insert()
        self.item = frappe.get_doc({
            "doctype": "Item", "item_code": "MANUAL-VAT-" + suffix,
            "item_group": "All Item Groups", "stock_uom": "Nos", "is_stock_item": 0,
            "opening_stock": 0,
        }).insert()

    def generated_invoice(self):
        group = {
            "customer": self.customer.name, "branch": None, "tpin": None,
            "currency_mode": "LOCAL", "currency_type": "LOCAL", "vehicle_group": None,
            "vehicle_classifications": set(),
            "items": [{"item_code": self.item.name, "qty": 1, "rate": 100,
                       "custom_final_rate": 100, "custom_original_rate": 100,
                       "custom_billing_decision": "Chargeable"}],
        }
        name = _create_sales_invoice_from_group(
            group, {self.customer.name: self.customer}, self.company.name, "USD",
            today(), today(), today(), False, 1, company_override=True,
        )
        return frappe.get_doc("Sales Invoice", name)

    def test_customer_flag_company_rule_and_default_template_do_not_add_vat(self):
        invoice = self.generated_invoice()
        self.assertFalse(invoice.taxes)
        self.assertFalse(invoice.taxes_and_charges)
        self.assertEqual(flt(invoice.total_taxes_and_charges), 0)
        self.assertEqual(flt(invoice.grand_total), 100)
        invoice.save()
        invoice.reload()
        self.assertFalse(invoice.taxes)
        self.assertEqual(flt(invoice.grand_total), 100)

    def test_manually_added_invoice_tax_is_preserved_on_save(self):
        self.customer.custom_vat_applicable = 0
        self.customer.db_update()
        invoice = self.generated_invoice()
        invoice.append("taxes", {"charge_type": "On Net Total", "account_head": self.tax_account.name,
                                 "rate": 16, "description": "Manual VAT"})
        invoice.save()
        invoice.reload()
        self.assertEqual(len(invoice.taxes), 1)
        self.assertEqual(flt(invoice.total_taxes_and_charges), 16)
        self.assertEqual(flt(invoice.grand_total), 116)
