"""Backward-compatible API exports; implementation lives in fleet.custom_py."""

from fleet.custom_py.classification_scheduler import (
    compute_vehicle_monthly_classification,
    generate_vehicle_classification_logs,
    sync_single_vehicle_classification_log,
)
