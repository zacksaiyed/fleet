"""Backward-compatible API exports; implementation lives in fleet.custom_py."""

from fleet.custom_py.advance_invoice import (
    create_advance_invoice,
    get_eligible_advance_vehicles,
    _parse_and_validate_vehicles,
    _get_allowed_customers,
    _is_vehicle_eligible,
    _advance_vehicle_conditions,
    _validate_dates,
    _store_advance_vehicle_details,
)
