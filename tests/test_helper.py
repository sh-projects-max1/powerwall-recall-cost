"""The pure parts of tools/tesla_history.py. No network."""

import base64
import hashlib
import importlib.util
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

spec = importlib.util.spec_from_file_location("tesla_history", Path(__file__).parents[1] / "tools" / "tesla_history.py")
th = importlib.util.module_from_spec(spec)
spec.loader.exec_module(th)

TZ = timezone(timedelta(hours=11))
ENTRY = {
    "timestamp": "2026-12-18T10:05:00+11:00",
    "consumer_energy_imported_from_grid": 500, "consumer_energy_imported_from_solar": 250,
    "consumer_energy_imported_from_battery": 250, "solar_energy_exported": 400,
    "grid_energy_imported": 500, "grid_energy_exported_from_solar": 100, "grid_energy_exported_from_battery": 20,
    "battery_energy_exported": 300, "battery_energy_imported_from_grid": 10, "battery_energy_imported_from_solar": 30,
}


def test_pkce_challenge_is_s256_of_the_verifier():
    v, c = th.make_pkce()
    assert 43 <= len(v) <= 128
    assert c == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    assert "=" not in c


def test_authorize_url():
    q = parse_qs(urlparse(th.authorize_url("CHAL", "STATE")).query)
    assert q["client_id"] == ["ownerapi"] and q["code_challenge"] == ["CHAL"] and q["state"] == ["STATE"]
    assert q["code_challenge_method"] == ["S256"] and q["scope"] == ["openid email offline_access"]
    assert q["redirect_uri"] == ["https://auth.tesla.com/void/callback"] and q["response_type"] == ["code"]
    assert th.authorize_url("C", "S").startswith("https://auth.tesla.com/oauth2/v3/authorize?")


def test_callback_checks_state_and_finds_code():
    url = "https://auth.tesla.com/void/callback?code=abc123&state=S&issuer=x"
    assert th.parse_callback(" " + url + " ", "S") == "abc123"
    with pytest.raises(ValueError, match="does not match"):
        th.parse_callback(url, "other")
    with pytest.raises(ValueError, match="no sign-in code"):
        th.parse_callback("https://auth.tesla.com/void/callback?state=S", "S")


def test_end_date_has_the_sites_offset():
    assert th.end_date_param(date(2026, 12, 18), TZ) == "2026-12-18T23:59:59+11:00"


def test_row_mapping_wh_to_kwh():
    when, v = th.map_row(ENTRY, TZ)
    assert when == datetime(2026, 12, 18, 10, 5, tzinfo=TZ)
    assert v == pytest.approx([1.0, 0.4, 0.5, 0.12, 0.3, 0.04])
    assert th.map_row({"timestamp": "2026-12-18T10:05:00+11:00"}, TZ)[1] == [0.0] * 6  # missing fields are 0


def test_day_rows_keep_only_that_day_and_drop_duplicates():
    other = {**ENTRY, "timestamp": "2026-12-19T00:00:00+11:00"}
    late = {**ENTRY, "timestamp": "2026-12-17T23:55:00+11:00"}
    again = {**ENTRY, "grid_energy_imported": 900}  # same time as ENTRY: one row survives
    rows = th.day_rows([other, ENTRY, late, again], date(2026, 12, 18), TZ)
    assert len(rows) == 1 and rows[0][1][2] == pytest.approx(0.9)
    assert th.day_rows(None, date(2026, 12, 18), TZ) == []


def test_csv_writing(tmp_path):
    p = tmp_path / "x.csv"
    th.write_csv(p, th.day_rows([ENTRY], date(2026, 12, 18), TZ))
    lines = p.read_text().splitlines()
    assert lines[0] == "timestamp,home_kwh,solar_kwh,grid_import_kwh,grid_export_kwh,battery_out_kwh,battery_in_kwh"
    assert lines[1] == "2026-12-18T10:05:00+11:00,1.0000,0.4000,0.5000,0.1200,0.3000,0.0400"
