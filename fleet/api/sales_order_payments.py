"""Backward-compatible API exports; implementation lives in fleet.custom_py."""

from fleet.custom_py.sales_order_payments import (
    enable_order_advance_allocation,
    allocate_generated_order_advances,
    apply_customer_subscription_rates,
    link_generated_invoice_orders,
    order_row_matches,
    validate_monthly_order_links,
)
