# Method

A precise description, so another implementation (for example a JavaScript web
page fed by Tesla app CSV exports) produces the same numbers from the same
hourly rows. The reference is `custom_components/powerwall_recall_cost/model.py`;
`tests/test_model.py` pins the battery step.

## Input

Hourly rows, keyed by the UTC start of the hour. Each row:

| field | meaning |
|---|---|
| `imp`, `exp` | grid import / export, kWh in the hour. `imp` missing = no data (a gap). |
| `solar` | solar generation kWh (0 if no solar) |
| `bout`, `bin` | battery discharge / charge kWh |
| `cost`, `comp` | what the import cost / what the export earned, in currency (may be missing) |
| `ev` | EV charger kWh (optional) |

Several grid, solar or battery sources are summed per hour. All values are the
hour's *change* (not a running total).

Settings: `units_total`, `kwh_per_unit` (13.5), `kw_per_unit` (5.0), `reserve`
(a fraction, 0.20), `grid_charge_below` (0.00), a time zone, `fault_start`,
optional `replaced_on`, and "now".

## Hours and ranges

- `first` = `fault_start` rounded **up** to a whole hour.
- `end` = `min(now, replaced_on)` rounded **down** to a whole hour. Only whole
  hours before `end` are used.
- Calibration hours: the 336 hours before `first`. Warm-up: the 24 hours before
  that. Counted hours: `first` up to (not including) `end`.
- Walk every hour from the start of warm-up to `end`, in order.

## Prices (per hour)

- `p_in = cost / imp` when `imp > 0.05` and `cost` exists; `p_out = comp / exp`
  when `exp > 0.05` and `comp` exists.
- Otherwise use the last known price **for the same hour of day** (hour of day
  in the local time zone), looking only at earlier hours in the walk.
- If there is none yet, use the mean price over the whole walk: the sum of
  `cost` over the hours that had an import price divided by the sum of their
  `imp` (likewise for export). If there are no such hours the mean is 0.
- Missing export compensation statistics altogether therefore gives export price 0.

## Gaps

An hour with no row, or with `imp` missing, is **skipped**. The first row after
a skipped hour is also skipped (its change covers the gap). The very first hour
of the walk is not treated as following a gap. A skipped hour leaves the model's
charge unchanged and is not counted anywhere except `skipped_hours` (counted
hours only).

## The model

`pack = units_total * kwh_per_unit`, `kw = units_total * kw_per_unit`. The model
starts at 50% charge (`pack * 0.5`) at the start of warm-up. For every usable
hour:

```
load = max(imp - exp + solar + bout - bin, 0)
net  = load - solar
(soc, m_imp, m_exp) = step(soc, net, 1, pack, kw, p_in <= grid_charge_below, reserve)
x = (imp - m_imp) * p_in - (exp - m_exp) * p_out
```

`step` (h in hours, `TAPER` = 9.7, 8.6, 7.3, 6.4, 5.7, 5.1, 4.5, 2.1, 2.0, 2.0,
`EFF` = 0.94):

```
pct   = soc / pack * 100
in_kw = kw if pct < 82 else TAPER[min(int((pct - 82) // 2), 9)] * kw / 10
room  = max(pack - soc, 0) / EFF
c = d = 0
if grid_charge:  c = max(0, min(in_kw * h, room))
elif net < 0:    c = min(-net, in_kw * h, room)
else:            d = min(net, kw * h, max(soc - reserve * pack, 0) * EFF)
g = net + c - d
return soc + c * EFF - d / EFF,  max(g, 0),  max(-g, 0)
```

## Totals

- Calibration: `n` = usable calibration hours. If `n >= 72`, `calibrated` and
  `bias_per_day = sum(x) / (n / 24)`; otherwise `bias_per_day = 0`.
  Model cost = sum of `m_imp*p_in - m_exp*p_out`; actual cost = sum of
  `imp*p_in - exp*p_out`; `bias_per_day * n/24 = actual - model`.
- Counted: `counted_hours` = usable counted hours; `gross = sum(x)`;
  `net = gross - bias_per_day * counted_hours / 24` (no clamping, so it can be
  negative); `extra_kwh = sum(imp - m_imp)` over counted hours with `p_in > 0`;
  with an EV sensor, `ev_cost = sum(x * min(1, ev / load))` over counted hours
  with `load > 0` (`ev` missing = 0).
- Daily rows (local date of the hour): `imp`, `exp`, `m_imp`, `m_exp`, `x`
  (extra cost, gross), the EV part of `x`, and the number of skipped hours.
  Daily extra costs add up to `gross`.

## Known limits

A model of a whole site is never exact; calibration removes the average error
but not hour-to-hour noise. Hourly data blurs fast events: on one reference site
the method gave $3.12 for a 44-hour outage against $3.31 from 5-minute data.
