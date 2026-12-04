# Copyright (c) 2026, XBarq Technologies and contributors
# For license information, please see license.txt

import json
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt
from erpnext.accounts.party import get_party_account
from fleet.fleet.doctype.payment_transaction_upload.payment_transaction_parser import (
    get_uploaded_file,
    extract_transactions
)


class PaymentTransactionUpload(Document):

    def validate(self):
        if self.docstatus == 0:
            self.import_payment_transactions()
        self.reset_amended_payment_entries()
        self.validate_receiving_account()
        self.validate_transactions()
        self.validate_split_payments()
        self.validate_duplicate_transactions()
        self.update_transaction_review_status()

    def before_submit(self):
        self.validate_mandatory_fields_before_submit()
        self.validate_duplicate_transactions()

    def on_submit(self):
        self.create_payment_entries()
        for row in self.payment_entries:
            row.db_set("review_status", "Payment Entry Created", update_modified=False)

    def validate_receiving_account(self):
        currency = frappe.get_cached_value("Company", self.company, "default_currency")
        for row in self.payment_entries:
            if not row.receiving_account and self.receiving_account:
                row.receiving_account = self.receiving_account
            if not row.receiving_account:
                continue
            frappe.get_doc("Account", row.receiving_account).check_permission("read")
            account = frappe.db.get_value("Account", row.receiving_account,
                ["company", "account_type", "is_group", "disabled", "account_currency"], as_dict=True)
            if (not account or account.company != self.company or account.is_group or account.disabled
                or account.account_type not in ("Bank", "Cash") or account.account_currency != currency):
                frappe.throw(_("Row {0}: Select an active Bank or Cash account in the company currency.").format(row.idx))

    def validate_transactions(self):

        for row in self.payment_entries:

            if flt(row.amount) <= 0:
                frappe.throw(
                    _("Row {0}: Amount must be greater than zero.")
                    .format(row.idx)
                )

            if not row.transaction_date:
                frappe.throw(
                    _("Row {0}: Transaction Date is mandatory.")
                    .format(row.idx)
                )

            if not self.is_new() and row.name:

                old_row = frappe.db.get_value(
                    "Payment Transaction Details",
                    row.name,
                    ["customer", "amount", "transaction_date",
                     "transaction_id", "account_id", "receiving_account"],
                    as_dict=True
                )

                if old_row and self.get_linked_payment_entries(row.name):

                    for fieldname in [
                        "customer",
                        "amount",
                        "transaction_date",
                        "transaction_id",
                        "account_id",
                        "receiving_account",
                    ]:
                        if str(old_row.get(fieldname) or "") != str(
                            row.get(fieldname) or ""
                        ):
                            if fieldname == "amount" and flt(
                                old_row.amount
                            ) == flt(row.amount):
                                continue

                            frappe.throw(
                                _("Row {0}: Transaction details cannot be "
                                  "modified after Payment Entry creation.")
                                .format(row.idx)
                            )

        old_doc = self.get_doc_before_save()

        if old_doc:

            current_rows = [row.name for row in self.payment_entries]

            for old_row in old_doc.payment_entries:

                if old_row.name not in current_rows:

                    if self.get_linked_payment_entries(old_row.name):
                        frappe.throw(
                            _("Row {0}: Cannot remove a transaction "
                              "linked to a Payment Entry.")
                            .format(old_row.idx)
                        )

            if (
                old_doc.company != self.company
                or old_doc.receiving_account != self.receiving_account
            ):
                for old_row in old_doc.payment_entries:
                    if self.get_linked_payment_entries(old_row.name):
                        frappe.throw(
                            _("Company and Receiving Account cannot be "
                              "changed after Payment Entry creation.")
                        )

    def get_linked_payment_entries(self, row_name):

        return frappe.get_all(
            "Payment Entry",
            filters={
                "custom_payment_transaction_upload": self.name,
                "custom_payment_transaction_details": row_name,
                "docstatus": ["!=", 2]
            },
            pluck="name",
            order_by="creation asc"
        )

    def create_payment_entries(self):

        created_entries = []

        for row in self.payment_entries:

            if not row.customer and not row.is_split_payment:
                continue

            existing_entries = self.get_linked_payment_entries(
                row.name
            )

            if existing_entries:

                row.db_set(
                    "payment_entry",
                    existing_entries[0],
                    update_modified=False
                )

                row.db_set(
                    "payment_entry_count",
                    len(existing_entries),
                    update_modified=False
                )

                continue

            details = self.get_split_details(row)

            row_payment_entries = []

            for detail in details:

                payment_entry = self.create_payment_entry(
                    row=row,
                    customer=detail["customer"],
                    amount=detail["amount"],
                    company=detail["company"],
                    receiving_account=detail["receiving_account"],
                    receivable_account=detail.get("receivable_account"),
                    sales_invoice=detail.get("sales_invoice"),
                )

                row_payment_entries.append(
                    payment_entry.name
                )

                created_entries.append(
                    payment_entry.name
                )

            if row_payment_entries:

                row.db_set(
                    "payment_entry",
                    row_payment_entries[0],
                    update_modified=False
                )

                row.db_set(
                    "payment_entry_count",
                    len(row_payment_entries),
                    update_modified=False
                )

        if created_entries:

            frappe.msgprint(
                _("{0} Draft Payment Entry(s) created successfully.")
                .format(len(created_entries)),
                alert=True,
                indicator="green"
            )

    def create_payment_entry(self, row, customer, amount, company=None, receiving_account=None, receivable_account=None, sales_invoice=None):

        company = company or self.company
        receiving_account = receiving_account or self.receiving_account

        amount = flt(amount)

        if amount <= 0:
            frappe.throw(_("Payment Amount must be greater than zero."))

        receivable_account = receivable_account or get_party_account(
            "Customer",
            customer,
            company
        )

        if not receivable_account:
            frappe.throw(
                _("Receivable Account not found for Customer {0}.")
                .format(customer)
            )

        company_currency = frappe.get_cached_value(
            "Company",
            company,
            "default_currency"
        )

        paid_from_currency = frappe.get_cached_value(
            "Account",
            receivable_account,
            "account_currency"
        )

        paid_to_currency = frappe.get_cached_value(
            "Account",
            receiving_account,
            "account_currency"
        )

        if (
            paid_from_currency != company_currency
            or paid_to_currency != company_currency
        ):
            frappe.throw(
                _("Only local currency transactions are supported.")
            )

        payment_entry = frappe.new_doc("Payment Entry")

        payment_entry.payment_type = "Receive"
        payment_entry.company = company
        payment_entry.posting_date = row.transaction_date

        payment_entry.party_type = "Customer"
        payment_entry.party = customer

        payment_entry.paid_from = receivable_account
        payment_entry.paid_to = receiving_account

        payment_entry.paid_from_account_currency = paid_from_currency
        payment_entry.paid_to_account_currency = paid_to_currency

        payment_entry.paid_amount = amount
        payment_entry.received_amount = amount

        payment_entry.source_exchange_rate = 1
        payment_entry.target_exchange_rate = 1

        payment_entry.reference_no = (
            row.transaction_id or row.name
        )

        payment_entry.reference_date = row.transaction_date

        payment_entry.custom_payment_transaction_upload = self.name
        payment_entry.custom_payment_transaction_details = row.name
        payment_entry.custom_original_amount = flt(row.amount)

        if sales_invoice:
            invoice = self.validate_split_invoice(sales_invoice, customer, company, receivable_account)
            payment_entry.append("references", {
                "reference_doctype": "Sales Invoice",
                "reference_name": invoice.name,
                "allocated_amount": min(amount, flt(invoice.outstanding_amount)),
            })

        payment_entry.insert()

        return payment_entry

    def on_trash(self):

        for row in self.payment_entries:

            if self.get_linked_payment_entries(row.name):

                frappe.throw(
                    _("Cannot delete Payment Transaction Upload "
                      "because linked Payment Entries exist.")
                )

    def validate_split_payments(self):

        invoices = set()
        for row in self.payment_entries:

            if not row.is_split_payment:

                row.split_payment_details = ""
                row.split_amount_summary = ""

                continue

            details = self.get_split_details(row)
            for detail in details:
                invoice = detail.get("sales_invoice")
                if invoice and invoice in invoices:
                    frappe.throw(_("Invoice {0} can only be selected once per upload.").format(invoice))
                if invoice:
                    invoices.add(invoice)
            row.split_payment_details = json.dumps(details)
            currency = frappe.get_cached_value("Company", self.company, "default_currency")
            row.split_amount_summary = " + ".join(
                "{0} ({1})".format(
                    frappe.format_value(detail["amount"], {"fieldtype": "Currency", "options": currency}),
                    detail["customer"]
                ) for detail in details
            )

    def get_split_amounts(self, row):
        return [detail["amount"] for detail in self.get_split_details(row)]

    def validate_split_invoice(self, name, customer, company, receivable_account):
        invoice = frappe.get_doc("Sales Invoice", name)
        invoice.check_permission("read")
        currency = frappe.get_cached_value("Company", company, "default_currency")
        if (invoice.docstatus != 1 or invoice.customer != customer or invoice.company != company
            or invoice.currency != currency or invoice.debit_to != receivable_account or flt(invoice.outstanding_amount) <= 0):
            frappe.throw(_("Invoice {0} must be submitted, outstanding and match the split customer, company and receivable account.").format(name))
        return invoice

    def get_split_details(self, row):
        if not row.is_split_payment:
            return [{"customer": row.customer, "amount": flt(row.amount), "company": self.company,
                     "receiving_account": row.receiving_account or self.receiving_account}]
        try:
            details = json.loads(row.split_payment_details or "[]")
        except (ValueError, TypeError):
            frappe.throw(_("Row {0}: Invalid Split Payment Details.").format(row.idx))
        if not isinstance(details, list) or len(details) < 2:
            frappe.throw(_("Row {0}: At least two split amounts are required.").format(row.idx))
        if not row.customer:
            frappe.throw(_("Row {0}: Select the parent Customer before splitting payment.").format(row.idx))
        precision = row.precision("amount")
        if precision is None:
            precision = 2
        source_currency = frappe.get_cached_value("Company", self.company, "default_currency")
        result = []
        seen_invoices = set()
        for idx, detail in enumerate(details, 1):
            if not isinstance(detail, dict):
                frappe.throw(_("Row {0}: Invalid split row.").format(row.idx))
            # Legacy amount-only splits retain their original parent routing.
            company = detail.get("company") if "company" in detail else self.company
            account = detail.get("receiving_account") if "receiving_account" in detail else (row.receiving_account or self.receiving_account)
            customer = detail.get("customer") if "customer" in detail else row.customer
            amount = flt(detail.get("amount"), precision)
            prefix = _("Row {0}, Split {1}: ").format(row.idx, idx)
            if not customer or not company or not account or amount <= 0:
                frappe.throw(prefix + _("Customer and positive Amount are required."))
            if row.receiving_account and account != row.receiving_account:
                frappe.throw(prefix + _("This split uses a different Receiving Account. Reset the split before changing it."))
            frappe.get_doc("Customer", customer).check_permission("read")
            if customer != row.customer and frappe.db.get_value("Customer", customer, "custom_parent_customer") != row.customer:
                frappe.throw(prefix + _("Customer must be the selected parent or its direct child."))
            frappe.get_doc("Company", company).check_permission("read")
            frappe.get_doc("Account", account).check_permission("read")
            account_data = frappe.db.get_value("Account", account,
                ["company", "account_type", "is_group", "disabled", "account_currency"], as_dict=True)
            if not account_data or account_data.company != company or account_data.is_group or account_data.disabled or account_data.account_type not in ("Bank", "Cash"):
                frappe.throw(prefix + _("Select a Bank or Cash ledger belonging to the split Company."))
            currency = frappe.get_cached_value("Company", company, "default_currency")
            if currency != source_currency or account_data.account_currency != currency:
                frappe.throw(prefix + _("Split Company and Receiving Account must use the original Company currency."))
            receivable = detail.get("receivable_account")
            if "receivable_account" in detail:
                if not receivable:
                    frappe.throw(prefix + _("Select a Receivable Account."))
                frappe.get_doc("Account", receivable).check_permission("read")
                receivable_data = frappe.db.get_value("Account", receivable,
                    ["company", "account_type", "is_group", "disabled", "account_currency"], as_dict=True)
                if (not receivable_data or receivable_data.company != company or
                    receivable_data.account_type != "Receivable" or receivable_data.is_group or
                    receivable_data.disabled or receivable_data.account_currency != currency):
                    frappe.throw(prefix + _("Select an active Receivable Account in the split Company and currency."))
            if self.docstatus == 1 and account_data.account_type == "Bank" and not str(row.transaction_id or "").strip():
                frappe.throw(prefix + _("Transaction ID is mandatory for Bank transactions."))
            split = {"customer": customer, "company": company, "receiving_account": account, "amount": amount}
            if "receivable_account" in detail:
                split["receivable_account"] = receivable
            if detail.get("sales_invoice"):
                invoice = detail["sales_invoice"]
                if invoice in seen_invoices:
                    frappe.throw(prefix + _("An invoice can only be selected once per transaction."))
                seen_invoices.add(invoice)
                self.validate_split_invoice(invoice, customer, company, receivable or get_party_account("Customer", customer, company))
                split["sales_invoice"] = invoice
            result.append(split)
        if flt(sum(detail["amount"] for detail in result), precision) != flt(row.amount, precision):
            frappe.throw(_("Row {0}: Total Split Amount must equal the original transaction amount.").format(row.idx))
        return result

    def before_cancel(self):

        submitted_entries = frappe.get_all(
            "Payment Entry",
            filters={
                "custom_payment_transaction_upload": self.name,
                "docstatus": 1
            },
            pluck="name"
        )

        if submitted_entries:

            frappe.throw(
                _(
                    "Cannot cancel Payment Transaction Upload. "
                    "Please cancel the following Payment Entries first:<br><br>{0}"
                ).format("<br>".join(submitted_entries))
            )

        self.delete_draft_payment_entries()

    def delete_draft_payment_entries(self):

        draft_entries = frappe.get_all(
            "Payment Entry",
            filters={
                "custom_payment_transaction_upload": self.name,
                "docstatus": 0
            },
            pluck="name"
        )

        for row in self.payment_entries:

            row.payment_entry = None
            row.payment_entry_count = 0
            row.review_status = "Customer Matched" if row.customer else "Unidentified"

            row.db_set(
                {
                    "payment_entry": None,
                    "payment_entry_count": 0,
                    "review_status": row.review_status
                },
                update_modified=False
            )

        for payment_entry in draft_entries:

            frappe.delete_doc(
                "Payment Entry",
                payment_entry
            )

        if draft_entries:

            frappe.msgprint(
                _("{0} Draft Payment Entry(s) deleted successfully.")
                .format(len(draft_entries)),
                alert=True,
                indicator="green"
            )
    
    def reset_amended_payment_entries(self):

        if not self.is_new():
            return

        if not self.get("amended_from"):
            return

        for row in self.payment_entries:

            row.payment_entry = None
            row.payment_entry_count = 0
    
    def import_payment_transactions(self):

        if self.docstatus != 0:
            return

        previous_doc = self.get_doc_before_save()

        previous_file = (
            previous_doc.file
            if previous_doc
            else None
        )

        previous_hash = (
            previous_doc.imported_file_hash
            if previous_doc
            else None
        )

        # Clear imported transactions when file is removed
        if not self.file:

            if previous_file or self.imported_file_hash:

                self.set("payment_entries", [])
                self.imported_file_hash = ""
                self.imported_transaction_count = 0

            return

        content, extension, file_hash = get_uploaded_file(
            self.file
        )

        # Preserve copied transactions and split configuration on amendment.
        if self.is_new() and self.get("amended_from") and self.payment_entries:
            original = frappe.get_doc(self.doctype, self.amended_from)
            if original.imported_file_hash == file_hash:
                self.imported_file_hash = file_hash
                self.imported_transaction_count = original.imported_transaction_count
                return

        # Prevent duplicate import of the same file
        if previous_hash == file_hash and previous_file == self.file and self.payment_entries:

            self.imported_file_hash = previous_hash

            self.imported_transaction_count = (
                previous_doc.imported_transaction_count
            )

            return

        # Extract new file before clearing existing transactions
        transactions = extract_transactions(
            content,
            extension
        )

        # Remove old transactions when replacing the file
        if previous_hash or (
            previous_file and previous_file != self.file
        ):

            self.set("payment_entries", [])

        existing_transactions = set()

        for row in self.payment_entries:

            if row.transaction_id:
                existing_transactions.add(str(row.transaction_id).strip().lower())

        imported_count = 0
        skipped_count = 0

        for transaction in transactions:

            transaction_id = transaction.get(
                "transaction_id"
            )

            account_id = transaction.get(
                "account_id"
            ) or ""

            key = str(transaction_id or "").strip().lower()

            if (
                transaction_id
                and key in existing_transactions
            ):

                frappe.throw(_("Duplicate transaction reference in import: {0}").format(transaction_id))

            customer = self.get_matching_customer(transaction.get("customer"))

            self.append(
                "payment_entries",
                {
                    "transaction_date": transaction.get(
                        "transaction_date"
                    ),
                    "transaction_id": transaction_id,
                    "account_id": account_id,
                    "amount": transaction.get("amount"),
                    "customer": customer,
                    "payment_entry_count": 0,
                    "is_split_payment": 0,
                    "split_payment_details": "",
                    "split_amount_summary": ""
                }
            )

            if transaction_id:
                existing_transactions.add(key)

            imported_count += 1

        self.imported_file_hash = file_hash

        self.imported_transaction_count = imported_count

        frappe.msgprint(
            _(
                "{0} transaction(s) imported successfully. "
                "{1} duplicate transaction(s) skipped."
            ).format(
                imported_count,
                skipped_count
            ),
            alert=True,
            indicator="green"
        )

    def get_matching_customer(self, customer):
        customer = str(customer or "").strip()
        if not customer:
            return None
        customer_id = frappe.db.exists("Customer", customer)
        if customer_id:
            return customer_id
        customers = frappe.get_all(
            "Customer", filters={"customer_name": customer},
            pluck="name", limit_page_length=2
        )
        return customers[0] if len(customers) == 1 else None

    def validate_mandatory_fields_before_submit(self):
        if not self.payment_entries:
            frappe.throw(_("Please add at least one payment transaction."))
        for row in self.payment_entries:
            if not row.receiving_account:
                frappe.throw(_("Row {0}: Select a Receiving Account before submission.").format(row.idx))
            account_type = frappe.db.get_value("Account", row.receiving_account, "account_type")
            if not row.customer and not row.is_split_payment:
                frappe.throw(_("Row {0}: Select Customer before submission.").format(row.idx))
            if not row.is_split_payment and account_type == "Bank" and not str(row.transaction_id or "").strip():
                frappe.throw(_("Row {0}: Transaction ID is mandatory for Bank transactions.").format(row.idx))

    def validate_duplicate_transactions(self):
        # Lock the company so overlapping split accounts cannot race on the same reference.
        frappe.db.sql("SELECT name FROM `tabCompany` WHERE name = %s FOR UPDATE", (self.company,))
        seen = {}
        for row in self.payment_entries:
            reference = str(row.transaction_id or "").strip()
            if not reference:
                continue
            key = reference.lower()
            accounts = self.get_transaction_accounts(row, self.receiving_account)
            if key in seen and (not accounts or not seen[key] or accounts & seen[key]):
                frappe.throw(_("Row {0}: Duplicate Transaction ID {1}.").format(row.idx, reference))
            seen[key] = seen.get(key, set()) | accounts
            duplicates = frappe.db.sql("""
                SELECT p.name AS upload, c.idx AS row_idx, p.receiving_account AS legacy_account,
                       c.receiving_account, c.is_split_payment, c.split_payment_details
                FROM `tabPayment Transaction Details` c
                INNER JOIN `tabPayment Transaction Upload` p ON p.name = c.parent
                WHERE p.docstatus < 2 AND p.company = %s
                AND LOWER(TRIM(c.transaction_id)) = %s AND p.name != %s
                AND c.parenttype = 'Payment Transaction Upload' AND c.parentfield = 'payment_entries'
                FOR UPDATE
            """, (self.company, key, self.name or ""), as_dict=True)
            for duplicate in duplicates:
                other_accounts = self.get_transaction_accounts(duplicate, duplicate.legacy_account)
                if not accounts or not other_accounts or accounts & other_accounts:
                    frappe.throw(_("Row {0}: Transaction ID {1} already exists in {2}, Row {3}.").format(row.idx, reference, duplicate.upload, duplicate.row_idx), title=_("Duplicate Transaction"))

    def get_transaction_accounts(self, row, legacy_account=None):
        default = row.get("receiving_account") or legacy_account
        if row.get("is_split_payment"):
            try:
                details = json.loads(row.get("split_payment_details") or "[]")
                if not isinstance(details, list) or any(not isinstance(item, dict) for item in details):
                    return set()
                accounts = [item.get("receiving_account") or default for item in details]
                return set(accounts) if accounts and all(accounts) else set()
            except (ValueError, TypeError):
                return set()
        return {default} if default else set()

    def update_transaction_review_status(self):
        for row in self.payment_entries:
            if self.get_linked_payment_entries(row.name):
                row.review_status = "Payment Entry Created"
            else:
                row.review_status = "Customer Matched" if row.customer or row.is_split_payment else "Unidentified"
