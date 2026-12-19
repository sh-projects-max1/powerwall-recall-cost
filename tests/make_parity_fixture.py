"""Write tests/fixtures/parity.json: synthetic hourly rows, prices and what the Python model makes of them.

The JavaScript port (web/model.js) must reproduce every number. Synthetic data only.
Run `python tests/make_parity_fixture.py` after changing model.py on purpose.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from pure import load
from synthetic import make_rows

model = load("model")
UTC = timezone.utc
OUT = Path(__file__).parent / "fixtures" / "parity.json"
ms = lambda t: int(t.timestamp() * 1000)  # noqa: E731


def tou(h: datetime, tz):
    """A plan: weekdays peak 17-22, weekends flat, a free hour 11-12 on weekdays."""
    t = h.astimezone(tz) + timedelta(minutes=30)
    if t.weekday() < 5:
        if 17 <= t.hour < 22:
            return 0.45, 0.04
        return (0.0, 0.06) if t.hour == 11 else (0.22, 0.06)
    return 0.27, 0.05


def case(name, tz_name, start, hours, fault, now, replaced, params, **site):
    tz = ZoneInfo(tz_name)
    rows = make_rows(hours, fault, start=start, **site)
    for k, h in enumerate(sorted(rows)):  # a few holes and a few missing-grid hours
        if k % 97 == 50 or k % 211 == 100:
            del rows[h]
        elif k % 131 == 7:
            rows[h].imp = None
    for h, r in rows.items():  # make the EV column non-trivial
        r.ev = (0.3 + (h.hour % 5) * 0.2) if params.has_ev else None
    walk_start = model.ceil_hour(fault) - timedelta(hours=model.CALIBRATION_HOURS + 24)
    end = model.floor_hour(min(now, replaced) if replaced else now)
    prices = {}
    t = walk_start
    while t < end:
        prices[t] = tou(t, tz)
        t += model.HOUR
    res = model.compute(rows, params, fault, now, replaced, tz, prices)
    d = asdict(res)
    d["last_hour"] = ms(res.last_hour) if res.last_hour else None
    d["days"] = [{**asdict(x), "date": x.date.isoformat()} for x in res.days]
    return {
        "name": name, "tz": tz_name, "params": asdict(params),
        "fault_start": ms(fault), "now": ms(now), "replaced_on": ms(replaced) if replaced else None,
        "rows": [[ms(h), r.imp, r.exp, r.solar, r.bout, r.bin, r.ev] for h, r in sorted(rows.items())],
        "prices": [[ms(h), p[0], p[1]] for h, p in prices.items()],
        "expected": d,
    }


def build() -> dict:
    s = datetime(2026, 9, 10, tzinfo=UTC)  # the window crosses Sydney's October daylight-saving start
    fault = s + timedelta(days=24, hours=8, minutes=30)
    return {"cases": [
        case("calibrated, gaps, EV", "Australia/Sydney", s, 24 * 40, fault, s + timedelta(days=36, hours=5, minutes=20),
             None, model.Params(units_total=2, has_ev=True), units_before=2, units_after=1, kwh_before=12.0),
        case("replaced, grid charging", "Australia/Sydney", s, 24 * 40, fault, s + timedelta(days=39),
             fault + timedelta(days=5, hours=3), model.Params(grid_charge_below=0.0, reserve=0.3),
             units_before=2, units_after=1),
        case("not calibrated, half-hour zone", "Australia/Adelaide", s + timedelta(days=22), 24 * 20, fault,
             s + timedelta(days=38), None, model.Params(units_total=3, kwh_per_unit=13.0),
             units_before=3, units_after=2),
    ]}


if __name__ == "__main__":
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(build(), indent=1) + "\n")
    print("wrote", OUT)
