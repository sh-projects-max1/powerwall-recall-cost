from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from homeassistant.components.http.auth import async_sign_path
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util, slugify

from . import report
from .const import (
    CONF_FAULT_START, CONF_GRID_CHARGE_BELOW, CONF_KW_PER_UNIT, CONF_KWH_PER_UNIT, CONF_OWNER_NAME,
    CONF_REPLACED_ON, CONF_RESERVE, CONF_SERIALS, CONF_SITE_ADDRESS, CONF_TESLA_REF,
    CONF_UNITS_RECALLED, CONF_UNITS_TOTAL, DEFAULT_GRID_CHARGE_BELOW, DEFAULT_KW_PER_UNIT,
    DEFAULT_KWH_PER_UNIT, DEFAULT_RESERVE, DOMAIN, REPORT_DIR, REPORT_URL, settings,
)
from .coordinator import parse_local
from .entity import RecallEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ReportButton(hass.data[DOMAIN][entry.entry_id])])


class ReportButton(RecallEntity, ButtonEntity):
    def __init__(self, c):
        super().__init__(c, "create_report")

    async def async_press(self) -> None:
        res = self.coordinator.data
        if res is None:
            raise HomeAssistantError("No figures yet: the extra cost has not been worked out.")
        hass = self.hass
        cfg = settings(self.coordinator.config_entry)
        tz = dt_util.get_default_time_zone()
        replaced = parse_local(cfg[CONF_REPLACED_ON]) if cfg.get(CONF_REPLACED_ON) else None
        meta = {
            "currency": hass.config.currency,
            "today": dt_util.now(),
            "fault_start": parse_local(cfg[CONF_FAULT_START]).astimezone(tz),
            "replaced_on": replaced.astimezone(tz) if replaced else None,
            "units_total": cfg[CONF_UNITS_TOTAL], "units_recalled": cfg[CONF_UNITS_RECALLED],
            "reserve": cfg.get(CONF_RESERVE, DEFAULT_RESERVE),
            "kwh_per_unit": cfg.get(CONF_KWH_PER_UNIT, DEFAULT_KWH_PER_UNIT),
            "kw_per_unit": cfg.get(CONF_KW_PER_UNIT, DEFAULT_KW_PER_UNIT),
            "grid_charge_below": cfg.get(CONF_GRID_CHARGE_BELOW, DEFAULT_GRID_CHARGE_BELOW),
            "owner_name": cfg.get(CONF_OWNER_NAME), "site_address": cfg.get(CONF_SITE_ADDRESS),
            "serials": cfg.get(CONF_SERIALS), "tesla_ref": cfg.get(CONF_TESLA_REF),
        }
        slug = slugify(self.coordinator.config_entry.title) or "powerwall_recall"
        pdf, csv_name = await hass.async_add_executor_job(
            report.write_report, Path(hass.config.path(REPORT_DIR)), slug, res, meta)
        links = []
        for label, name in (("PDF", pdf), ("CSV", csv_name)):
            url = async_sign_path(hass, REPORT_URL.format(filename=name), timedelta(days=1),
                                  use_content_user=True)
            # target="_blank": HA's app turns a plain same-site link into an in-app route
            # (a blank page); a link with a target is left to the browser, which downloads it.
            links.append(f'- <a href="{url}" target="_blank">{label}: {name}</a>')
        persistent_notification.async_create(
            hass,
            "Your claim report is ready. The links work for 24 hours; the files stay in "
            f"`{REPORT_DIR}` in your Home Assistant config folder.\n\n" + "\n".join(links),
            title="Powerwall recall report", notification_id=f"{DOMAIN}_report")
