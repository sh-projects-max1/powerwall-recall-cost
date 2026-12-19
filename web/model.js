// The healthy-site model: a line-for-line port of custom_components/powerwall_recall_cost/model.py.
// Times are epoch milliseconds of the UTC hour start. See docs/METHOD.md.
import { HOUR_MS, localDate } from "./tz.js";

export const TAPER = [9.7, 8.6, 7.3, 6.4, 5.7, 5.1, 4.5, 2.1, 2.0, 2.0];
export const EFF = 0.94;
export const CALIBRATION_HOURS = 336;
export const MIN_CALIBRATION_HOURS = 72;

/** One step. net = kWh the site needs (+) or has spare (-). Returns [soc, grid_import, grid_export]. */
export function step(soc, net, h, pack, kw, gridCharge, reserve) {
  const pct = soc / pack * 100;
  const inKw = pct < 82 ? kw : TAPER[Math.min(Math.floor((pct - 82) / 2), 9)] * kw / 10;
  const room = Math.max(pack - soc, 0) / EFF;
  let c = 0, d = 0;
  if (gridCharge) c = Math.max(0, Math.min(inKw * h, room));
  else if (net < 0) c = Math.min(-net, inKw * h, room);
  else d = Math.min(net, kw * h, Math.max(soc - reserve * pack, 0) * EFF);
  const g = net + c - d;
  return [soc + c * EFF - d / EFF, Math.max(g, 0), Math.max(-g, 0)];
}

export const floorHour = (t) => t - ((t % HOUR_MS) + HOUR_MS) % HOUR_MS;
export const ceilHour = (t) => { const f = floorHour(t); return f === t ? f : f + HOUR_MS; };

/** The hours walked: [start, end) where start is the warm-up start. */
export function walk(faultStart, now, replacedOn) {
  const first = ceilHour(faultStart);
  const end = floorHour(replacedOn != null ? Math.min(now, replacedOn) : now);
  const calStart = first - CALIBRATION_HOURS * HOUR_MS;
  return { first, end, calStart, start: calStart - 24 * HOUR_MS };
}

/**
 * rows: Map hourMs -> {imp (null = gap), exp, solar, bout, bin, ev}.
 * prices: Map hourMs -> [pIn, pOut] (or a function of the hour) covering every hour walked.
 * params: {units_total, kwh_per_unit, kw_per_unit, reserve (fraction), grid_charge_below, has_ev}.
 */
export function compute(rows, params, faultStart, now, replacedOn, tz, prices) {
  const { first, end, calStart, start } = walk(faultStart, now, replacedOn);
  const price = typeof prices === "function" ? prices : (h) => prices.get(h);
  const pack = params.units_total * params.kwh_per_unit;
  const kw = params.units_total * params.kw_per_unit;
  let soc = pack * 0.5;
  const res = {
    gross: 0, net: 0, bias_per_day: 0, calibrated: false, calibration_days: 0,
    calibration_model_cost: 0, calibration_actual_cost: 0, counted_hours: 0, counted_days: 0,
    skipped_hours: 0, extra_kwh: 0, ev_cost: null, last_hour: null, days: [],
  };
  let calN = 0, calX = 0, calModel = 0, calActual = 0, evTotal = 0, prevHad = true;
  const days = new Map();
  const dayOf = (h) => {
    const k = localDate(h, tz);
    if (!days.has(k)) days.set(k, { date: k, imp: 0, exp: 0, m_imp: 0, m_exp: 0, extra_cost: 0, ev_cost: 0, skipped: 0 });
    return days.get(k);
  };
  for (let h = start; h < end; h += HOUR_MS) {
    const r = rows.get(h);
    const has = r !== undefined && r.imp !== null;
    const usable = has && prevHad; // the first row after a gap spans the gap
    prevHad = has;
    const counted = h >= first;
    if (!usable) {
      if (counted) { res.skipped_hours += 1; dayOf(h).skipped += 1; }
      continue;
    }
    const load = Math.max(r.imp - r.exp + r.solar + r.bout - r.bin, 0.0);
    const [pi, po] = price(h);
    let mImp, mExp;
    [soc, mImp, mExp] = step(soc, load - r.solar, 1.0, pack, kw, pi <= params.grid_charge_below, params.reserve);
    const x = (r.imp - mImp) * pi - (r.exp - mExp) * po;
    if (h < first) {
      if (h >= calStart) {
        calN += 1;
        calX += x;
        calModel += mImp * pi - mExp * po;
        calActual += r.imp * pi - r.exp * po;
      }
      continue;
    }
    res.counted_hours += 1;
    res.gross += x;
    if (pi > 0) res.extra_kwh += r.imp - mImp;
    const share = params.has_ev && load > 0 ? Math.min(1.0, (r.ev || 0.0) / load) : 0.0;
    evTotal += x * share;
    res.last_hour = h;
    const d = dayOf(h);
    d.imp += r.imp;
    d.exp += r.exp;
    d.m_imp += mImp;
    d.m_exp += mExp;
    d.extra_cost += x;
    d.ev_cost += x * share;
  }
  res.calibrated = calN >= MIN_CALIBRATION_HOURS;
  res.calibration_days = calN / 24;
  res.calibration_model_cost = calModel;
  res.calibration_actual_cost = calActual;
  res.bias_per_day = res.calibrated ? calX / (calN / 24) : 0.0;
  res.counted_days = res.counted_hours / 24;
  res.net = res.gross - res.bias_per_day * res.counted_hours / 24;
  res.ev_cost = params.has_ev ? evTotal : null;
  res.days = [...days.keys()].sort().map((k) => days.get(k));
  return res;
}
