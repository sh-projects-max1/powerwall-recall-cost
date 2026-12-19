// The electricity plan: time-of-use periods, validation, and the price of an hour.
import { HOUR_MS, localParts } from "./tz.js";

/** "08:30" -> 510; "24:00" -> 1440; anything else -> null. */
export function parseHM(s) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(s).trim());
  if (!m) return null;
  const v = +m[1] * 60 + +m[2];
  return +m[2] < 60 && v <= 1440 ? v : null;
}

export const fmtHM = (v) => `${String(Math.floor(v / 60)).padStart(2, "0")}:${String(v % 60).padStart(2, "0")}`;

/**
 * periods: [{from: "HH:MM", to: "HH:MM", buy: "c/kWh", sell: "c/kWh"}] as typed.
 * Returns {errors: [plain-words strings], periods: [{from, to, buy, sell}] in minutes and c/kWh, sorted}.
 */
export function validate(periods, label) {
  const errors = [];
  const ok = [];
  periods.forEach((p, i) => {
    const n = `${label}, period ${i + 1}`;
    const from = parseHM(p.from), to = parseHM(p.to);
    const buy = p.buy === "" ? NaN : Number(p.buy), sell = p.sell === "" ? NaN : Number(p.sell);
    if (from === null || to === null) return errors.push(`${n}: times must look like 08:30 (use 24:00 for midnight at the end).`);
    if (from === 0 && to === 0) return errors.push(`${n}: it starts and ends at 00:00. For all day use 00:00 to 24:00.`);
    if (to <= from) return errors.push(`${n}: ends (${fmtHM(to)}) at or before it starts (${fmtHM(from)}). Split a period that crosses midnight in two.`);
    if (Number.isNaN(buy) || Number.isNaN(sell)) return errors.push(`${n}: enter a buy price and a sell price in cents per kWh (0 is fine).`);
    ok.push({ from, to, buy, sell });
  });
  if (errors.length) return { errors, periods: [] };
  ok.sort((a, b) => a.from - b.from);
  let at = 0;
  for (const p of ok) {
    if (p.from > at) errors.push(`${label}: nothing covers ${fmtHM(at)} to ${fmtHM(p.from)}.`);
    else if (p.from < at) errors.push(`${label}: periods overlap between ${fmtHM(p.from)} and ${fmtHM(Math.min(at, p.to))}.`);
    at = Math.max(at, p.to);
  }
  if (at < 1440) errors.push(`${label}: nothing covers ${fmtHM(at)} to 24:00.`);
  return { errors, periods: ok };
}

/** Prices for an hour, in $/kWh [buy, sell]: the period holding its midpoint (HH:30 local). plan: {weekday, weekend|null}. */
export function priceOf(plan, hourMs, tz) {
  const p = localParts(hourMs + HOUR_MS / 2, tz);
  const table = plan.weekend && (p.dow === 0 || p.dow === 6) ? plan.weekend : plan.weekday;
  const mins = p.h * 60 + p.mi;
  const row = table.find((r) => mins >= r.from && mins < r.to);
  return [row.buy / 100, row.sell / 100];
}
