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

## Web page and helper script

The web page (`web/`) runs this same method in the browser (`web/model.js` is a
line-for-line port of `model.py`; `tests/fixtures/parity.json` and
`node --test web/tests/*.test.js` check every number to 1e-9). It builds the hourly rows
and prices itself:

**Hours.** Hours are UTC hours, as above. All 5-minute readings from all files
are keyed by their time, so a day loaded twice counts once. Each reading goes
into the hour it falls in. An hour with fewer than 10 of its 12 readings has no
row (a gap); with 10 or 11 the sums are scaled up by 12/n.

**Tesla app Day files** (`Date time, Home, Powerwall, Solar, Grid` in kW, plus a
`Vehicle`/`Car` column on some sites; found by header name). Each row is
instantaneous power, so its energy is kW × 5/60 kWh. Grid is split into import
(+) and export (−), and the Powerwall into discharge (+, `bout`) and charge
(−, `bin`), *before* summing to hours. `solar` is the Solar column. `ev` is the
vehicle column when there is one (it is part of Home), otherwise there is no EV
share. The app's one-decimal sampling makes grid import about 3 % low against
Tesla's own history.

**History file** (`tools/tesla_history.py`): `timestamp, home_kwh, solar_kwh,
grid_import_kwh, grid_export_kwh, battery_out_kwh, battery_in_kwh`, 5-minute
energy in kWh, summed per hour as they are. There is no EV column.

**Where the prices come from (web page only).** The optional plan lookup reads the
Consumer Data Right product reference data that the AER publishes through Energy
Made Easy, straight from the browser. Usage prices are GST-inclusive as published,
feed-in is as published, and daily supply, controlled load and demand charges are
left out. Only today's prices exist there, so the table is today's plan, not the
price in force during an outage; the owner can edit it. It fills the table below.

**Prices.** The owner enters a time-of-use table (optionally a second one for
Saturday and Sunday) in c/kWh. An hour is priced at its midpoint: the hour's
start plus 30 minutes, read in the site's local time, picks the period
(`from <= time < to`) and the weekday or weekend table. These prices are passed
to the model as `prices` (hour → (buy, sell) in $/kWh), so the price-filling
rules above are not used. For zones on a half-hour offset (Adelaide, Darwin) the
hours are still UTC hours, so the midpoint falls at HH:00 or HH:30 local time.

**Range.** "Now" is the earlier of the real time and 5 minutes after the last
reading loaded, so a half-day file does not count the rest of the day as a gap.
