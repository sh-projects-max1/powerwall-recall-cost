"""The healthy-site model and the extra-cost calculation.

Pure Python, no Home Assistant import (CI fails if one appears), so the same
arithmetic can be ported to JavaScript. See docs/METHOD.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo

# Measured kW for a 10 kW pair above 82 % charge, per 2 % band.
TAPER = [9.7, 8.6, 7.3, 6.4, 5.7, 5.1, 4.5, 2.1, 2.0, 2.0]
EFF = 0.94  # each way
HOUR = timedelta(hours=1)
CALIBRATION_HOURS = 336
MIN_CALIBRATION_HOURS = 72
MIN_PRICE_KWH = 0.05


def step(soc, net, h, pack, kw, grid_charge, reserve):
    """One step. net = kWh the site needs (+) or has spare (-).

    Returns (soc, grid_import, grid_export).
    """
    pct = soc / pack * 100
    in_kw = kw if pct < 82 else TAPER[min(int((pct - 82) // 2), 9)] * kw / 10
    room = max(pack - soc, 0) / EFF
    c = d = 0.0
    if grid_charge:
        c = max(0, min(in_kw * h, room))
    elif net < 0:
        c = min(-net, in_kw * h, room)
    else:
        d = min(net, kw * h, max(soc - reserve * pack, 0) * EFF)
    g = net + c - d
    return soc + c * EFF - d / EFF, max(g, 0), max(-g, 0)


@dataclass
class Row:
    """One hour of statistics. `imp` None means no grid data: the hour is a gap."""

    imp: float | None = None
    exp: float = 0.0
    solar: float = 0.0
    bout: float = 0.0
    bin: float = 0.0
    cost: float | None = None  # None: no cost statistic for this hour
    comp: float | None = None
    ev: float | None = None


@dataclass
class Params:
    units_total: int = 2
    kwh_per_unit: float = 13.5
    kw_per_unit: float = 5.0
    reserve: float = 0.20  # fraction
    grid_charge_below: float = 0.0
    has_ev: bool = False


@dataclass
class Day:
    date: date
    imp: float = 0.0
    exp: float = 0.0
    m_imp: float = 0.0
    m_exp: float = 0.0
    extra_cost: float = 0.0
    ev_cost: float = 0.0
    skipped: int = 0


@dataclass
class Result:
    gross: float = 0.0
    net: float = 0.0
    bias_per_day: float = 0.0
    calibrated: bool = False
    calibration_days: float = 0.0
    calibration_model_cost: float = 0.0
    calibration_actual_cost: float = 0.0
    counted_hours: int = 0
    counted_days: float = 0.0
    skipped_hours: int = 0
    extra_kwh: float = 0.0
    ev_cost: float | None = None
    last_hour: datetime | None = None
    days: list[Day] = field(default_factory=list)


def floor_hour(t: datetime) -> datetime:
    return t.replace(minute=0, second=0, microsecond=0)


def ceil_hour(t: datetime) -> datetime:
    f = floor_hour(t)
    return f if f == t else f + HOUR


def _prices(rows: dict, hours: list, tz: tzinfo):
    """Hourly (p_in, p_out), filling gaps in the cost data. Both dicts keyed by hour."""
    ins = [(h, r) for h in hours if (r := rows.get(h)) and r.imp is not None]
    kin = [r for _, r in ins if r.imp > MIN_PRICE_KWH and r.cost is not None]
    kout = [r for _, r in ins if r.exp > MIN_PRICE_KWH and r.comp is not None]
    mean_in = sum(r.cost for r in kin) / sum(r.imp for r in kin) if kin else 0.0
    mean_out = sum(r.comp for r in kout) / sum(r.exp for r in kout) if kout else 0.0
    last_in: dict[int, float] = {}
    last_out: dict[int, float] = {}
    p_in: dict = {}
    p_out: dict = {}
    for h, r in ins:
        hod = h.astimezone(tz).hour
        if r.imp > MIN_PRICE_KWH and r.cost is not None:
            last_in[hod] = r.cost / r.imp
        if r.exp > MIN_PRICE_KWH and r.comp is not None:
            last_out[hod] = r.comp / r.exp
        # The price of an hour is its own when it has one, else the last
        # known for that hour of day, else the whole-range mean.
        p_in[h] = last_in.get(hod, mean_in)
        p_out[h] = last_out.get(hod, mean_out)
    return p_in, p_out


def compute(rows: dict, params: Params, fault_start: datetime, now: datetime,
            replaced_on: datetime | None, tz: tzinfo, prices: dict | None = None) -> Result:
    """Run the healthy model over `rows` (UTC hour start -> Row) and total the extra cost.

    `prices` (UTC hour start -> (p_in, p_out)), when given, replaces the prices
    worked out from the rows' cost and compensation: it must cover every hour walked.
    """
    first = ceil_hour(fault_start)
    end = floor_hour(min(now, replaced_on) if replaced_on else now)
    cal_start = first - timedelta(hours=CALIBRATION_HOURS)
    start = cal_start - timedelta(hours=24)
    hours = []
    t = start
    while t < end:
        hours.append(t)
        t += HOUR
    if prices is None:
        p_in, p_out = _prices(rows, hours, tz)
    else:
        p_in = {h: p[0] for h, p in prices.items()}
        p_out = {h: p[1] for h, p in prices.items()}

    pack = params.units_total * params.kwh_per_unit
    kw = params.units_total * params.kw_per_unit
    soc = pack * 0.5
    res = Result()
    cal_n = 0
    cal_x = cal_model = cal_actual = 0.0
    days: dict[date, Day] = {}
    ev_total = 0.0
    prev_had = True
    for h in hours:
        r = rows.get(h)
        has = r is not None and r.imp is not None
        usable = has and prev_had  # the first row after a gap spans the gap
        prev_had = has
        counted = h >= first
        if not usable:
            if counted:
                res.skipped_hours += 1
                d = days.setdefault(h.astimezone(tz).date(), Day(h.astimezone(tz).date()))
                d.skipped += 1
            continue
        load = max(r.imp - r.exp + r.solar + r.bout - r.bin, 0.0)
        pi, po = p_in[h], p_out[h]
        soc, m_imp, m_exp = step(soc, load - r.solar, 1.0, pack, kw, pi <= params.grid_charge_below, params.reserve)
        x = (r.imp - m_imp) * pi - (r.exp - m_exp) * po
        if h < first:
            if h >= cal_start:
                cal_n += 1
                cal_x += x
                cal_model += m_imp * pi - m_exp * po
                cal_actual += r.imp * pi - r.exp * po
            continue
        res.counted_hours += 1
        res.gross += x
        if pi > 0:
            res.extra_kwh += r.imp - m_imp
        share = min(1.0, (r.ev or 0.0) / load) if params.has_ev and load > 0 else 0.0
        ev_total += x * share
        res.last_hour = h
        day = h.astimezone(tz).date()
        d = days.setdefault(day, Day(day))
        d.imp += r.imp
        d.exp += r.exp
        d.m_imp += m_imp
        d.m_exp += m_exp
        d.extra_cost += x
        d.ev_cost += x * share

    res.calibrated = cal_n >= MIN_CALIBRATION_HOURS
    res.calibration_days = cal_n / 24
    res.calibration_model_cost = cal_model
    res.calibration_actual_cost = cal_actual
    res.bias_per_day = cal_x / (cal_n / 24) if res.calibrated else 0.0
    res.counted_days = res.counted_hours / 24
    res.net = res.gross - res.bias_per_day * res.counted_hours / 24
    res.ev_cost = ev_total if params.has_ev else None
    res.days = [days[k] for k in sorted(days)]
    return res
