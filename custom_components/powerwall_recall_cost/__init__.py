"""Powerwall Recall Cost."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change

from .const import DOMAIN, REPORT_DIR
from .coordinator import RecallCoordinator
from .http import ReportView

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = RecallCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    folder = hass.config.path(REPORT_DIR)
    if not hass.data[DOMAIN].get("view"):
        hass.http.register_view(ReportView(folder))
        hass.data[DOMAIN]["view"] = True
    async def _refresh(_now) -> None:  # async, so HA runs it on the event loop
        await coordinator.async_request_refresh()

    entry.async_on_unload(async_track_time_change(hass, _refresh, minute=20, second=0))
    entry.async_on_unload(entry.add_update_listener(
        lambda hass, entry: hass.config_entries.async_reload(entry.entry_id)))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return ok
