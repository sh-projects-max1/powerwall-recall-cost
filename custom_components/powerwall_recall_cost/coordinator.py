"""Recompute the extra cost from long-term statistics."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import stats
from .const import (
    CONF_EV_SENSOR, CONF_FAULT_START, CONF_GRID_CHARGE_BELOW, CONF_KW_PER_UNIT, CONF_KWH_PER_UNIT,
    CONF_REPLACED_ON, CONF_RESERVE, CONF_UNITS_TOTAL, DEFAULT_GRID_CHARGE_BELOW,
    DEFAULT_KW_PER_UNIT, DEFAULT_KWH_PER_UNIT, DEFAULT_RESERVE, DOMAIN, settings,
)
from .model import CALIBRATION_HOURS, Params, ceil_hour, compute

_LOGGER = logging.getLogger(__name__)


def parse_local(value: str):
    """A datetime-selector string (naive, local time) as an aware datetime."""
    dt = dt_util.parse_datetime(value)
    return dt_util.as_utc(dt) if dt else None


class RecallCoordinator(DataUpdateCoordinator):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=None)

    async def _async_update_data(self):
        cfg = settings(self.config_entry)
        src = await stats.async_get_sources(self.hass)
        if not src.ok:
            raise UpdateFailed(
                "Set up your Energy dashboard first: Settings > Dashboards > Energy, "
                "add your grid with a price, and your battery.")
        ev = cfg.get(CONF_EV_SENSOR) or None
        fault = parse_local(cfg[CONF_FAULT_START])
        replaced = parse_local(cfg[CONF_REPLACED_ON]) if cfg.get(CONF_REPLACED_ON) else None
        now = dt_util.utcnow()
        start = ceil_hour(fault) - timedelta(hours=CALIBRATION_HOURS + 24)
        rows = await stats.async_get_rows(self.hass, src, ev, start, now)
        params = Params(
            units_total=int(cfg[CONF_UNITS_TOTAL]),
            kwh_per_unit=float(cfg.get(CONF_KWH_PER_UNIT, DEFAULT_KWH_PER_UNIT)),
            kw_per_unit=float(cfg.get(CONF_KW_PER_UNIT, DEFAULT_KW_PER_UNIT)),
            reserve=float(cfg.get(CONF_RESERVE, DEFAULT_RESERVE)) / 100,
            grid_charge_below=float(cfg.get(CONF_GRID_CHARGE_BELOW, DEFAULT_GRID_CHARGE_BELOW)),
            has_ev=bool(ev),
        )
        return await self.hass.async_add_executor_job(
            compute, rows, params, fault, now, replaced, dt_util.get_default_time_zone())
