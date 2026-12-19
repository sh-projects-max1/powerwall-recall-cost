"""Read the Energy dashboard's sources and the hourly statistics behind them."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from homeassistant.core import HomeAssistant

from .rows import build_rows


@dataclass
class Sources:
    grid_in: list = field(default_factory=list)
    grid_out: list = field(default_factory=list)
    cost: list = field(default_factory=list)
    comp: list = field(default_factory=list)
    solar: list = field(default_factory=list)
    bat_out: list = field(default_factory=list)
    bat_in: list = field(default_factory=list)
    priced: bool = False  # every grid import has a price set

    @property
    def ok(self) -> bool:
        return bool(self.grid_in and self.priced and self.bat_out and self.bat_in)

    def ids(self, ev: str | None) -> set:
        s = {*self.grid_in, *self.grid_out, *self.cost, *self.comp, *self.solar, *self.bat_out, *self.bat_in}
        return s | ({ev} if ev else set())


def parse_sources(energy_sources: list) -> Sources:
    """Both the older flow_from/flow_to layout and the newer flat grid source."""
    s = Sources(priced=True)
    for src in energy_sources:
        kind = src.get("type")
        if kind == "grid":
            for f in src.get("flow_from") or ([src] if src.get("stat_energy_from") else []):
                sid = f.get("stat_energy_from")
                if not sid:
                    continue
                s.grid_in.append(sid)
                s.cost.append(f.get("stat_cost") or f"{sid}_cost")
                s.priced &= bool(f.get("stat_cost") or f.get("entity_energy_price")
                                 or f.get("number_energy_price") is not None)
            for f in src.get("flow_to") or ([src] if src.get("stat_energy_to") else []):
                sid = f.get("stat_energy_to")
                if sid:
                    s.grid_out.append(sid)
                    s.comp.append(f.get("stat_compensation") or f"{sid}_compensation")
        elif kind == "solar" and src.get("stat_energy_from"):
            s.solar.append(src["stat_energy_from"])
        elif kind == "battery":
            if src.get("stat_energy_from"):
                s.bat_out.append(src["stat_energy_from"])
            if src.get("stat_energy_to"):
                s.bat_in.append(src["stat_energy_to"])
    s.priced = s.priced and bool(s.grid_in)
    return s


async def async_get_sources(hass: HomeAssistant) -> Sources:
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    return parse_sources((manager.data or {}).get("energy_sources", []))


def _fetch(hass: HomeAssistant, start: datetime, end: datetime, ids: set) -> dict:
    from homeassistant.components.recorder.statistics import statistics_during_period

    return statistics_during_period(hass, start, end, ids, "hour", None, {"change"})


async def async_get_rows(hass: HomeAssistant, src: Sources, ev: str | None,
                         start: datetime, end: datetime) -> dict:
    from homeassistant.components.recorder import get_instance

    stats = await get_instance(hass).async_add_executor_job(_fetch, hass, start, end, src.ids(ev))
    return build_rows(stats, src.grid_in, src.grid_out, src.solar, src.bat_out, src.bat_in,
                      src.cost, src.comp, ev)


async def async_ev_has_sum(hass: HomeAssistant, entity_id: str) -> bool:
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import get_metadata

    meta = await get_instance(hass).async_add_executor_job(
        lambda: get_metadata(hass, statistic_ids={entity_id}))
    return bool(meta.get(entity_id) and meta[entity_id][1].get("has_sum"))
