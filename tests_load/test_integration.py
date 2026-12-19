from __future__ import annotations

import csv
import re
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from synthetic import make_rows

from custom_components.powerwall_recall_cost import stats
from custom_components.powerwall_recall_cost.const import DOMAIN, REPORT_DIR, settings

GRID_OK = [
    {"type": "grid", "stat_energy_from": "sensor.imp", "stat_energy_to": "sensor.exp",
     "stat_cost": None, "stat_compensation": None, "entity_energy_price": None,
     "number_energy_price": 0.3},
    {"type": "battery", "stat_energy_from": "sensor.b_out", "stat_energy_to": "sensor.b_in"},
    {"type": "solar", "stat_energy_from": "sensor.sol"},
]
OLD_FORMAT = [
    {"type": "grid", "flow_from": [{"stat_energy_from": "sensor.imp", "stat_cost": "sensor.imp_cost"}],
     "flow_to": [{"stat_energy_to": "sensor.exp", "stat_compensation": None}]},
    GRID_OK[1],
]
FAULT_DAYS = 5


def fault_start():
    return (dt_util.now() - timedelta(days=FAULT_DAYS)).replace(minute=0, second=0, microsecond=0)


def rows():
    f = fault_start().astimezone(dt_util.UTC)
    start = f - timedelta(days=15)
    n = int((dt_util.utcnow() - start).total_seconds() // 3600)
    return make_rows(n, f, start=start)


def entry(**extra):
    data = {"name": "Powerwall recall", "units_total": 2, "units_recalled": 1,
            "fault_start": fault_start().strftime("%Y-%m-%d %H:%M:%S"), "reserve": 20, **extra}
    return MockConfigEntry(domain=DOMAIN, title="Powerwall recall", data=data, unique_id="powerwall_recall")


@pytest.fixture
def patched():
    async def get_sources(hass):
        return stats.parse_sources(GRID_OK)

    async def get_rows(hass, src, ev, start, end):
        return rows()

    with patch.object(stats, "async_get_sources", get_sources), \
            patch.object(stats, "async_get_rows", get_rows):
        yield


def test_parse_both_formats():
    for fmt in (GRID_OK, OLD_FORMAT):
        s = stats.parse_sources(fmt)
        assert s.ok and s.grid_in == ["sensor.imp"] and s.grid_out == ["sensor.exp"]
    assert s.cost == ["sensor.imp_cost"] and s.comp == ["sensor.exp_compensation"]
    assert stats.parse_sources(GRID_OK).cost == ["sensor.imp_cost"]
    assert not stats.parse_sources([GRID_OK[0]]).ok  # no battery
    unpriced = [{**GRID_OK[0], "number_energy_price": None}, GRID_OK[1]]
    assert not stats.parse_sources(unpriced).ok


async def test_config_flow(hass: HomeAssistant, patched):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "name": "Powerwall recall", "units_total": 2, "units_recalled": 3,
        "fault_start": "2020-01-01 08:00:00", "reserve": 20})
    assert result["errors"] == {"units_recalled": "recalled_more_than_total"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {
        "name": "Powerwall recall", "units_total": 2, "units_recalled": 1,
        "fault_start": fault_start().strftime("%Y-%m-%d %H:%M:%S"), "reserve": 20})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerwall_recall_extra_cost") is not None


async def test_config_flow_aborts_without_energy_dashboard(hass: HomeAssistant):
    async def none(hass):
        return stats.parse_sources([])

    with patch.object(stats, "async_get_sources", none):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "no_energy_dashboard"


async def test_options_flow(hass: HomeAssistant, patched):
    e = entry(site_address="1 Example St")
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    result = await hass.config_entries.options.async_init(e.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        "fault_start": "2026-01-15 09:00:00", "reserve": 10, "grid_charge_below": 0,
        "kwh_per_unit": 13.5, "kw_per_unit": 5, "owner_name": "A Owner"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert e.options["owner_name"] == "A Owner" and e.options["replaced_on"] is None
    # A field set at setup and cleared in options stays cleared.
    assert settings(e)["site_address"] is None


async def test_hourly_refresh(hass: HomeAssistant, patched):
    """The :20 trigger refreshes on the event loop (a plain lambda ran in a worker thread)."""
    e = entry()
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    calls = []
    real = stats.async_get_rows

    async def counted(*a):
        calls.append(1)
        return await real(*a)

    with patch.object(stats, "async_get_rows", counted):
        async_fire_time_changed(hass, dt_util.utcnow().replace(minute=20, second=0) + timedelta(hours=1))
        await hass.async_block_till_done()
    assert calls


async def test_sensors(hass: HomeAssistant, patched):
    e = entry()
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    st = hass.states.get("sensor.powerwall_recall_extra_cost")
    assert float(st.state) > 0
    a = st.attributes
    assert a["calibrated"] is True and a["calibration_days"] == 14 and a["skipped_hours"] == 0
    assert round(a["gross"] - a["bias_per_day"] * a["counted_days"], 2) == pytest.approx(float(st.state), abs=0.011)
    assert float(hass.states.get("sensor.powerwall_recall_extra_grid_energy").state) > 0
    assert hass.states.get("sensor.powerwall_recall_ev_share") is None


async def test_report_button_and_view(hass: HomeAssistant, patched, hass_client_no_auth, tmp_path):
    await async_setup_component(hass, "http", {})
    e = entry(owner_name="A Owner")
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    cost = hass.states.get("sensor.powerwall_recall_extra_cost").state
    await hass.services.async_call("button", "press", {"entity_id": "button.powerwall_recall_create_claim_report"}, blocking=True)
    folder = tmp_path_config(hass)
    pdfs = list(folder.glob("*.pdf"))
    csvs = list(folder.glob("*.csv"))
    assert len(pdfs) == 1 and len(csvs) == 1
    with open(csvs[0]) as f:
        table = list(csv.reader(f))
    assert table[0][0] == "Date" and len(table) > 2
    gross = sum(float(r[5]) for r in table[1:])
    assert gross == pytest.approx(float(hass.states.get("sensor.powerwall_recall_extra_cost").attributes["gross"]), abs=0.05)
    assert float(cost) > 0

    notes = hass.data["persistent_notification"]
    msg = next(iter(notes.values()))["message"]
    # Links carry target="_blank", or HA's app routes the click in-app to a blank page.
    links = re.findall(r'<a href="(/api/powerwall_recall_cost/report/[^"]+)" target="_blank">', msg)
    assert len(links) == 2
    client = await hass_client_no_auth()
    assert (await client.get(links[0])).status == 200
    assert (await client.get(links[1])).status == 200
    unsigned = links[0].split("?")[0]
    assert (await client.get(unsigned)).status == 401
    # a signed link to a name that is not a report file or does not exist
    bad = async_sign_path(hass, "/api/powerwall_recall_cost/report/..%2Fconfiguration.yaml", timedelta(minutes=5), use_content_user=True)
    assert (await client.get(bad)).status == 404
    missing = async_sign_path(hass, "/api/powerwall_recall_cost/report/nothing-2026-01-01.pdf", timedelta(minutes=5), use_content_user=True)
    assert (await client.get(missing)).status == 404


def tmp_path_config(hass):
    from pathlib import Path
    return Path(hass.config.path(REPORT_DIR))


async def test_ev_sensor_adds_share_and_is_validated(hass: HomeAssistant, patched):
    async def no_sum(hass, entity_id):
        return False

    with patch.object(stats, "async_ev_has_sum", no_sum):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {
            "name": "x", "units_total": 2, "units_recalled": 1,
            "fault_start": fault_start().strftime("%Y-%m-%d %H:%M:%S"), "reserve": 20,
            "ev_sensor": "sensor.ev_energy"})
    assert result["errors"] == {"ev_sensor": "ev_no_statistics"}
    e = entry(ev_sensor="sensor.ev_energy")
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.powerwall_recall_ev_share") is not None


def test_versions_agree():
    import json
    from pathlib import Path

    from custom_components.powerwall_recall_cost.const import VERSION
    m = json.loads((Path(__file__).parents[1] / "custom_components/powerwall_recall_cost/manifest.json").read_text())
    assert m["version"] == VERSION
