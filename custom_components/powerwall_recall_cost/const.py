"""Constants and the config-entry settings."""

from __future__ import annotations

DOMAIN = "powerwall_recall_cost"
VERSION = "0.1.0"  # keep in step with manifest.json (a test checks)

CONF_NAME = "name"
CONF_UNITS_TOTAL = "units_total"
CONF_UNITS_RECALLED = "units_recalled"
CONF_FAULT_START = "fault_start"
CONF_RESERVE = "reserve"
CONF_EV_SENSOR = "ev_sensor"
CONF_REPLACED_ON = "replaced_on"
CONF_GRID_CHARGE_BELOW = "grid_charge_below"
CONF_KWH_PER_UNIT = "kwh_per_unit"
CONF_KW_PER_UNIT = "kw_per_unit"
CONF_OWNER_NAME = "owner_name"
CONF_SITE_ADDRESS = "site_address"
CONF_SERIALS = "serials"
CONF_TESLA_REF = "tesla_ref"

DEFAULT_NAME = "Powerwall recall"
DEFAULT_RESERVE = 20
DEFAULT_GRID_CHARGE_BELOW = 0.0
DEFAULT_KWH_PER_UNIT = 13.5
DEFAULT_KW_PER_UNIT = 5.0

REPORT_DIR = "powerwall_recall_cost"
REPORT_URL = "/api/powerwall_recall_cost/report/{filename}"
REPORT_FILE_RE = r"^[a-z0-9_]+-\d{4}-\d{2}-\d{2}\.(pdf|csv)$"


def settings(entry) -> dict:
    """The entry's data with its options on top."""
    return {**entry.data, **entry.options}
