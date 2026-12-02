# Copyright (c) 2026, XBarq Technologies and Contributors
# See license.txt

import json

import frappe
from frappe.tests.utils import FrappeTestCase


class TestPaymentTransactionUpload(FrappeTestCase):
	def test_payment_entry_link_fields_exist(self):
		for fieldname in (
			"custom_payment_transaction_upload",
			"custom_payment_transaction_details",
			"custom_original_amount",
		):
			self.assertTrue(frappe.db.has_column("Payment Entry", fieldname), fieldname)

		upload = frappe.new_doc("Payment Transaction Upload")
		self.assertEqual(upload.get_linked_payment_entries("test-transaction"), [])

	def test_transaction_accounts_use_split_accounts(self):
		upload = frappe.new_doc("Payment Transaction Upload")
		row = frappe._dict(
			receiving_account="Default Account",
			is_split_payment=1,
			split_payment_details=json.dumps([
				{"receiving_account": "First Account"},
				{"receiving_account": "Second Account"},
			]),
		)
		self.assertEqual(upload.get_transaction_accounts(row), {"First Account", "Second Account"})

	def test_missing_transaction_account_is_not_treated_as_known(self):
		upload = frappe.new_doc("Payment Transaction Upload")
		row = frappe._dict(receiving_account=None, is_split_payment=0)
		self.assertEqual(upload.get_transaction_accounts(row), set())
