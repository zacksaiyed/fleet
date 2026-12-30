"""Backward-compatible API exports; implementation lives in fleet.custom_py."""

from fleet.custom_py.sales_order import (
    get_vehicle_installation_items,
    _installation_items,
    validate_vehicle_customer,
    installation_billing_month,
    validate_installation_charges,
    installation_in_sales_order,
    _current_sales_order,
    _customer_component_rate,
)
