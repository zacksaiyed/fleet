"""Backward-compatible API exports; implementation lives in fleet.custom_py."""

from fleet.custom_py.sales_order_advance import (
    get_customer_advance_defaults,
    get_advance_start_date,
    get_advance_items,
    _selected_vehicle_docs,
    pricing_key,
    validate_order,
    prepare_invoice,
    check_invoice_overlap,
)
