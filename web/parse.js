// Reading Tesla files into 5-minute energy points, and 5-minute points into hourly model rows.
import { HOUR_MS } from "./tz.js";

const FIVE_MIN_H = 5 / 60;
export const MIN_ROWS_PER_HOUR = 10; // of 12; an hour with fewer is a gap

const cells = (line) => line.split(",").map((c) => c.trim());

/**
 * Parse one file's text. Returns {kind: "app" | "helper", hasEv, points: [{t, imp, exp, solar, bout, bin, ev}]}
 * (t = epoch ms, energies in kWh for that 5 minutes). Throws Error with a plain-words message.
 */
export function parseFile(text) {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).filter((l) => l.trim() !== "");
  if (lines.length < 2) throw new Error("The file is empty.");
  const head = cells(lines[0]);
  const col = (re) => head.findIndex((h) => re.test(h));
  const body = lines.slice(1).map(cells);

  if (head[0] === "timestamp" && head.includes("grid_import_kwh")) {
    const ix = Object.fromEntries(head.map((h, i) => [h, i]));
    const need = ["home_kwh", "solar_kwh", "grid_import_kwh", "grid_export_kwh", "battery_out_kwh", "battery_in_kwh"];
    if (need.some((n) => !(n in ix))) throw new Error("This history file is missing some columns. Make it again with tesla_history.py.");
    const points = [];
    for (const r of body) {
      const t = Date.parse(r[0]);
      const v = need.map((n) => parseFloat(r[ix[n]]));
      if (Number.isNaN(t) || v.some(Number.isNaN)) continue;
      points.push({ t, solar: v[1], imp: v[2], exp: v[3], bout: v[4], bin: v[5], ev: 0 });
    }
    return { kind: "helper", hasEv: false, points };
  }

  const iDate = col(/^date time$/i), iHome = col(/^home\b/i), iGrid = col(/^grid\b/i);
  if (iDate < 0 || iHome < 0 || iGrid < 0) {
    if (iDate < 0 && (iHome >= 0 || iGrid >= 0 || /^(date|month|year)$/i.test(head[0]))) {
      throw new Error("This looks like a Month or Year export (daily totals). Only Day-view files work: open the Day tab in the Tesla app, then download.");
    }
    throw new Error("This is not a Tesla app Day export (it needs the columns Date time, Home and Grid).");
  }
  const iPw = col(/^powerwall\b/i), iSolar = col(/^solar\b/i), iEv = col(/^(vehicle|car)\b/i);
  const points = [];
  for (const r of body) {
    const t = Date.parse(r[iDate]);
    const home = parseFloat(r[iHome]), grid = parseFloat(r[iGrid]);
    if (Number.isNaN(t) || Number.isNaN(home) || Number.isNaN(grid)) continue;
    const pw = iPw >= 0 ? parseFloat(r[iPw]) || 0 : 0;
    const solar = iSolar >= 0 ? parseFloat(r[iSolar]) || 0 : 0;
    const ev = iEv >= 0 ? parseFloat(r[iEv]) || 0 : 0;
    // kW to kWh for 5 minutes; grid and battery are split into import/export before any summing.
    points.push({
      t, imp: Math.max(grid, 0) * FIVE_MIN_H, exp: Math.max(-grid, 0) * FIVE_MIN_H, solar: solar * FIVE_MIN_H,
      bout: Math.max(pw, 0) * FIVE_MIN_H, bin: Math.max(-pw, 0) * FIVE_MIN_H, ev: ev * FIVE_MIN_H,
    });
  }
  if (!points.length) throw new Error("No usable rows were found in this file.");
  return { kind: "app", hasEv: iEv >= 0, points };
}

/** Sum 5-minute points (Map t -> point, so a repeated day counts once) into hourly model rows (UTC hours). */
export function hourly(points, hasEv) {
  const acc = new Map();
  for (const p of points.values()) {
    const h = p.t - ((p.t % HOUR_MS) + HOUR_MS) % HOUR_MS;
    const a = acc.get(h) || { n: 0, imp: 0, exp: 0, solar: 0, bout: 0, bin: 0, ev: 0 };
    a.n += 1;
    for (const k of ["imp", "exp", "solar", "bout", "bin", "ev"]) a[k] += p[k];
    acc.set(h, a);
  }
  const rows = new Map();
  for (const [h, a] of acc) {
    if (a.n < MIN_ROWS_PER_HOUR) continue;
    const f = 12 / a.n; // scale up an hour with a few rows missing
    rows.set(h, { imp: a.imp * f, exp: a.exp * f, solar: a.solar * f, bout: a.bout * f, bin: a.bin * f, ev: hasEv ? a.ev * f : null });
  }
  return rows;
}
