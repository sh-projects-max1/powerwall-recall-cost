from datetime import datetime, timedelta, timezone

import pytest
from pure import load
from synthetic import START, UTC, make_rows

model = load("model")
rows_mod = load("rows")

VECTORS = [
    ((13.5, 3.0, 1, 27.0, 10, False, 0.20), (10.3085, 0.0, 0.0)),
    ((20.0, -6.0, 1, 27.0, 10, False, 0.20), (25.64, 0.0, 0.0)),
    ((25.0, -6.0, 1, 27.0, 10, False, 0.20), (27.0, 0.0, 3.8723)),
    ((6.0, 4.0, 1, 27.0, 10, False, 0.20), (5.4, 3.436, 0.0)),
    ((10.0, 1.0, 1, 13.5, 5, True, 0.20), (13.5, 4.7234, 0.0)),
    ((13.0, 0.5, 1, 13.5, 5, False, 0.04), (12.4681, 0.0, 0.0)),
]


@pytest.mark.parametrize("args,expected", VECTORS)
def test_step_vectors(args, expected):
    assert tuple(round(v, 4) for v in model.step(*args)) == expected


FAULT = START + timedelta(days=20, hours=8, minutes=30)  # first counted hour 09:00
NOW = datetime(2026, 1, 24, 9, 30, tzinfo=UTC)  # 72 whole hours counted from 09:00 on the 21st
HOURS = 24 * 24 + 24
P = model.Params()


def run(rows, params=P, now=NOW, replaced_on=None, tz=UTC):
    return model.compute(rows, params, FAULT, now, replaced_on, tz)


def test_healthy_site_costs_nothing():
    r = run(make_rows(HOURS, FAULT + timedelta(days=99)))
    assert r.calibrated and r.counted_hours == 72
    assert abs(r.gross) < 1e-9 and abs(r.bias_per_day) < 1e-9


def test_lost_unit_costs_money_and_bias_is_subtracted():
    # Before the fault the real site's packs are 12 kWh, not the model's 13.5: a model error.
    r = run(make_rows(HOURS, FAULT, kwh_before=12.0))
    assert r.gross > 0
    assert r.bias_per_day != 0
    assert r.net == pytest.approx(r.gross - r.bias_per_day * r.counted_hours / 24)
    assert r.extra_kwh > 0
    assert sum(d.extra_cost for d in r.days) == pytest.approx(r.gross)
    assert r.last_hour == datetime(2026, 1, 24, 8, tzinfo=UTC)


def test_bias_is_actual_minus_model():
    r = run(make_rows(HOURS, FAULT, kwh_before=12.0))
    assert r.bias_per_day * r.calibration_days == pytest.approx(
        r.calibration_actual_cost - r.calibration_model_cost)


def test_price_fallback_uses_same_hour_of_day():
    # One-unit site, so the late-evening hours import (and are priced) every day.
    full = run(make_rows(HOURS, FAULT, units_before=1))
    holes = run(make_rows(HOURS, FAULT, units_before=1, cost_missing=lambda h: h >= FAULT and h.hour in (20, 21)))
    assert holes.gross == pytest.approx(full.gross)


def test_no_cost_data_at_all_prices_everything_at_zero():
    r = run(make_rows(HOURS, FAULT, cost_missing=lambda h: True))
    assert r.extra_kwh == 0  # nothing is priced above zero, so no hour counts


def test_gap_skips_the_gap_and_the_row_after():
    rows = make_rows(HOURS, FAULT)
    del rows[FAULT.replace(minute=0) + timedelta(hours=10)]  # 18:00 on the first fault day
    r = run(rows)
    assert r.skipped_hours == 2 and r.counted_hours == 70


def test_replaced_on_stops_counting():
    r = run(make_rows(HOURS, FAULT), replaced_on=datetime(2026, 1, 22, 9, 30, tzinfo=UTC))
    # 09:00 on the 21st to 09:00 on the 22nd, whole hours only
    assert r.counted_hours == 24


def test_ev_share():
    p = model.Params(has_ev=True)
    r = run(make_rows(HOURS, FAULT, ev_share=0.5), params=p)
    assert r.ev_cost == pytest.approx(r.gross * 0.5)
    assert sum(d.ev_cost for d in r.days) == pytest.approx(r.ev_cost)
    assert run(make_rows(HOURS, FAULT)).ev_cost is None


def test_uncalibrated_when_little_data():
    rows = {h: x for h, x in make_rows(HOURS, FAULT).items() if h >= FAULT - timedelta(hours=48)}
    r = run(rows)
    assert not r.calibrated and r.bias_per_day == 0 and r.net == r.gross


def test_days_group_in_local_time():
    tz = timezone(timedelta(hours=10))
    r = run(make_rows(HOURS, FAULT), tz=tz)
    assert r.days[0].date.isoformat() == "2026-01-21"
    assert sum(d.imp for d in r.days) == pytest.approx(
        sum(x.imp for h, x in make_rows(HOURS, FAULT).items() if datetime(2026, 1, 21, 9, tzinfo=UTC) <= h < datetime(2026, 1, 24, 9, tzinfo=UTC)))


def test_build_rows_sums_sources_and_flags_gaps():
    t0 = START.timestamp()
    stats = {
        "a": [{"start": t0, "change": 1.0}, {"start": t0 + 3600, "change": None}],
        "b": [{"start": t0, "change": 2.0}],
        "c": [{"start": t0, "change": 0.3}],
    }
    rows = rows_mod.build_rows(stats, ["a", "b"], [], [], [], [], ["c"], [], None)
    assert rows[START].imp == 3.0 and rows[START].cost == 0.3 and rows[START].comp is None
    assert START + timedelta(hours=1) not in rows
