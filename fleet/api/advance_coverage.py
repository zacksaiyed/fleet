"""Backward-compatible API exports; implementation lives in fleet.custom_py."""

from fleet.custom_py.advance_coverage import (
    get_annual_advance_coverage,
    covered_days,
    advance_waiver_reason,
    waive_installation,
    uncovered_periods,
)
