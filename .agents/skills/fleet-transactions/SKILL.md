---
name: fleet-transactions
description: Use for Fleet billing periods, subscriptions, advances, invoice overlap, taxes, payment imports, Job completion, vehicle swaps, Stock Entry, reservations and cancellation.
---

# Trace a Fleet transaction

Read [workflows](../../../docs/engineering/workflows.md) and the matching hook registration. Identify who may act and what must be unchanged on retry, denial, rollback and cancellation.

- Billing example — trace an overlapping advance through sales_order_advance.py and custom_py/billing.py. Compare drafts and submitted coverage, installation/removal date, activity cutoff, waived rows, effective rate, currency rounding, tax and outstanding. Check approval and fiscal guard for the selected company. Include draft, submit, cancel, amend and duplicate request.
- Stock example — follow a completed Job through swap or transfer. Trace old and new item, reservation and source/target warehouses. Compare global stock company to billing company. Check Serial and Batch Bundle where applicable. Keep posting and cancellation in ERPNext controllers.
- Payment example — verify File access, duplicate reference locking, split totals, invoice currency and draft Payment Entry linkage. Never equate upload submit with GL posting.
- Compare two competing operations under MariaDB with isolated fixtures. Confirm no duplicate Stock Entry, billing interval or remote submission. Assert ledger and audit effects in both directions. Do not update GL Entry, Stock Ledger Entry or Bin directly.

Start with the nearest fleet/tests module, including test_sales_order_advance, test_job_stock_movement or test_zra_sales_guard. Follow [test safety](../../../docs/engineering/operations.md). Consult [ERPNext](https://docs.frappe.io/erpnext/) and [Frappe hooks](https://docs.frappe.io/framework/user/en/python-api/hooks).
