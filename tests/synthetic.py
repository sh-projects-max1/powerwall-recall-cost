"""A synthetic site: solar 09-15 (4 kW), evening load 17-22 (3 kW), 0.5 kW base."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pure import load

model = load("model")
UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)


def tariff(h: datetime):
    peak = 17 <= h.hour < 22
    return (0.40 if peak else 0.20), 0.05


def make_rows(hours, fault_at, start=START, units_before=2, units_after=1, kwh_before=13.5, ev_share=0.0,
              cost_missing=lambda h: False):
    """Simulate the real site: `units_before` until `fault_at`, `units_after` after."""
    soc = {n: n * 13.5 * 0.5 for n in (units_before, units_after)}
    rows = {}
    for i in range(hours):
        h = start + timedelta(hours=i)
        n = units_before if h < fault_at else units_after
        kwh = kwh_before if h < fault_at else 13.5
        solar = 4.0 if 9 <= h.hour < 15 else 0.0
        load = 0.5 + (3.0 if 17 <= h.hour < 22 else 0.0)
        net = load - solar
        s, imp, exp = model.step(soc[n] if h >= fault_at else soc[n], net, 1.0, n * kwh, n * 5.0, False, 0.2)
        soc[n] = s
        g = imp - exp
        pi, po = tariff(h)
        rows[h] = model.Row(
            imp=imp, exp=exp, solar=solar, bout=max(net - g, 0), bin=max(g - net, 0),
            cost=None if cost_missing(h) else imp * pi, comp=exp * po, ev=load * ev_share,
        )
    return rows
