from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util, slugify

from . import stats
from .const import (
    CONF_EV_SENSOR, CONF_FAULT_START, CONF_GRID_CHARGE_BELOW, CONF_KW_PER_UNIT, CONF_KWH_PER_UNIT,
    CONF_NAME, CONF_OWNER_NAME, CONF_REPLACED_ON, CONF_RESERVE, CONF_SERIALS, CONF_SITE_ADDRESS,
    CONF_TESLA_REF, CONF_UNITS_RECALLED, CONF_UNITS_TOTAL, DEFAULT_GRID_CHARGE_BELOW,
    DEFAULT_KW_PER_UNIT, DEFAULT_KWH_PER_UNIT, DEFAULT_NAME, DEFAULT_RESERVE, DOMAIN, settings,
)

_EV = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="energy"))


def _num(lo, hi, step=1, unit=None, mode="box"):
    extra = {"unit_of_measurement": unit} if unit else {}
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=lo, max=hi, step=step, mode=selector.NumberSelectorMode(mode), **extra))


def _text():
    return selector.TextSelector()


async def _check_ev(hass, user_input) -> dict:
    ev = user_input.get(CONF_EV_SENSOR)
    if ev and not await stats.async_ev_has_sum(hass, ev):
        return {CONF_EV_SENSOR: "ev_no_statistics"}
    return {}


_CLEARABLE = (CONF_REPLACED_ON, CONF_EV_SENSOR, CONF_OWNER_NAME, CONF_SITE_ADDRESS, CONF_SERIALS,
              CONF_TESLA_REF)


class PowerwallRecallConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        return PowerwallRecallOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not (await stats.async_get_sources(self.hass)).ok:
            return self.async_abort(reason="no_energy_dashboard")
        errors: dict = {}
        if user_input is not None:
            if int(user_input[CONF_UNITS_RECALLED]) > int(user_input[CONF_UNITS_TOTAL]):
                errors[CONF_UNITS_RECALLED] = "recalled_more_than_total"
            fault = dt_util.as_utc(dt_util.parse_datetime(user_input[CONF_FAULT_START]))
            if fault > dt_util.utcnow():
                errors[CONF_FAULT_START] = "date_in_future"
            errors |= await _check_ev(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(slugify(user_input[CONF_NAME]))
                self._abort_if_unique_id_configured()
                data = {k: (int(v) if k in (CONF_UNITS_TOTAL, CONF_UNITS_RECALLED) else v)
                        for k, v in user_input.items()}
                return self.async_create_entry(title=user_input[CONF_NAME], data=data)
        d = user_input or {}
        schema = vol.Schema({
            vol.Required(CONF_NAME, default=d.get(CONF_NAME, DEFAULT_NAME)): _text(),
            vol.Required(CONF_UNITS_TOTAL, default=d.get(CONF_UNITS_TOTAL, 2)): _num(1, 10),
            vol.Required(CONF_UNITS_RECALLED, default=d.get(CONF_UNITS_RECALLED, 1)): _num(1, 10),
            vol.Required(CONF_FAULT_START, default=d.get(CONF_FAULT_START)): selector.DateTimeSelector(),
            vol.Required(CONF_RESERVE, default=d.get(CONF_RESERVE, DEFAULT_RESERVE)): _num(0, 100, unit="%"),
            vol.Optional(CONF_EV_SENSOR, description={"suggested_value": d.get(CONF_EV_SENSOR)}): _EV,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)


class PowerwallRecallOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict = {}
        if user_input is not None:
            errors = await _check_ev(self.hass, user_input)
            if not errors:
                # A cleared optional field is missing from user_input; store None so it
                # overrides a value given at setup (settings() lays options over data).
                return self.async_create_entry(data={k: None for k in _CLEARABLE} | user_input)
        cur = user_input or settings(self.config_entry)
        sv = lambda k: {"suggested_value": cur.get(k)}  # noqa: E731
        schema = vol.Schema({
            vol.Required(CONF_FAULT_START, default=cur.get(CONF_FAULT_START)): selector.DateTimeSelector(),
            vol.Optional(CONF_REPLACED_ON, description=sv(CONF_REPLACED_ON)): selector.DateTimeSelector(),
            vol.Required(CONF_RESERVE, default=cur.get(CONF_RESERVE, DEFAULT_RESERVE)): _num(0, 100, unit="%"),
            vol.Required(CONF_GRID_CHARGE_BELOW,
                         default=cur.get(CONF_GRID_CHARGE_BELOW, DEFAULT_GRID_CHARGE_BELOW)): _num(-1, 1, 0.01),
            vol.Required(CONF_KWH_PER_UNIT, default=cur.get(CONF_KWH_PER_UNIT, DEFAULT_KWH_PER_UNIT)): _num(1, 30, 0.1),
            vol.Required(CONF_KW_PER_UNIT, default=cur.get(CONF_KW_PER_UNIT, DEFAULT_KW_PER_UNIT)): _num(1, 20, 0.1),
            vol.Optional(CONF_EV_SENSOR, description=sv(CONF_EV_SENSOR)): _EV,
            vol.Optional(CONF_OWNER_NAME, description=sv(CONF_OWNER_NAME)): _text(),
            vol.Optional(CONF_SITE_ADDRESS, description=sv(CONF_SITE_ADDRESS)): _text(),
            vol.Optional(CONF_SERIALS, description=sv(CONF_SERIALS)): _text(),
            vol.Optional(CONF_TESLA_REF, description=sv(CONF_TESLA_REF)): _text(),
        })
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
