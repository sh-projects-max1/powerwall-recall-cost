import test from "node:test";
import assert from "node:assert/strict";
import { parseFile, hourly } from "../parse.js";
import { validate, priceOf } from "../plan.js";
import { zonedToUtc, localDate, longDate } from "../tz.js";

// Synthetic Tesla-app Day file for 2026-12-18 in Sydney (+11:00): constant 1.2 kW home, 0.6 kW solar, grid 0.6 import.
function appFile({ extra = "", header = "Date time,Home (kW),Powerwall (kW),Solar (kW),Grid (kW),Energy Remaining (%)", rows = 288 } = {}) {
  const lines = [header];
  const t0 = Date.UTC(2026, 11, 17, 13); // 00:00 local
  for (let i = 0; i < rows; i++) {
    const t = new Date(t0 + i * 300000);
    const loc = new Date(t.getTime() + 11 * 3600000).toISOString().slice(0, 19) + "+11:00";
    lines.push(`${loc},1.2,0.0,0.6,0.6,${i % 3 === 0 ? 80 : ""}${extra}`);
  }
  return "\uFEFF" + lines.join("\r\n"); // BOM, CRLF, no final newline
}

test("app file: strips the BOM, ignores the % column, converts kW to kWh", () => {
  const f = parseFile(appFile());
  assert.equal(f.kind, "app");
  assert.equal(f.points.length, 288);
  const rows = hourly(new Map(f.points.map((p) => [p.t, p])), f.hasEv);
  assert.equal(rows.size, 24);
  const r = [...rows.values()][0];
  assert.ok(Math.abs(r.imp - 0.6) < 1e-12 && r.exp === 0 && Math.abs(r.solar - 0.6) < 1e-12 && r.ev === null);
});

test("app file: columns are found by name, in any order, and a vehicle column gives the EV", () => {
  const head = "Date time,Vehicle (kW),Grid (kW),Home (kW),Solar (kW),Powerwall (kW)";
  const f = parseFile(head + "\n2026-12-18T10:00:00+11:00,2.4,-1.2,3.0,4.0,-0.2\n");
  assert.ok(f.hasEv);
  const p = f.points[0];
  assert.ok(Math.abs(p.exp - 0.1) < 1e-12 && p.imp === 0 && Math.abs(p.bin - 0.2 / 12) < 1e-12 && Math.abs(p.ev - 0.2) < 1e-12);
});

test("app file: no Solar column is fine; missing Home or Grid is refused", () => {
  assert.equal(parseFile("Date time,Home (kW),Powerwall (kW),Grid (kW)\n2026-12-18T10:00:00+11:00,1,0,1").points[0].solar, 0);
  assert.throws(() => parseFile("Date time,Home (kW),Solar (kW)\n2026-12-18T10:00:00+11:00,1,1"), /Date time, Home and Grid/);
});

test("a Month/Year export is explained", () => {
  assert.throws(() => parseFile("Date,Home (kWh),Solar (kWh),Grid imported (kWh)\n2026-12-01,10,5,5"), /Day-view/);
});

test("helper file is read as energy, and repeated days count once", () => {
  const csv = "timestamp,home_kwh,solar_kwh,grid_import_kwh,grid_export_kwh,battery_out_kwh,battery_in_kwh\n" +
    Array.from({ length: 12 }, (_, i) => `2026-12-18T10:${String(i * 5).padStart(2, "0")}:00+11:00,0.1,0.05,0.02,0,0.01,0`).join("\n");
  const a = parseFile(csv), b = parseFile(csv);
  assert.equal(a.kind, "helper");
  const pts = new Map();
  for (const p of [...a.points, ...b.points]) pts.set(p.t, p);
  const r = [...hourly(pts, false).values()][0];
  assert.ok(Math.abs(r.imp - 0.24) < 1e-12 && Math.abs(r.bout - 0.12) < 1e-12);
});

test("an hour with fewer than 10 of 12 rows is a gap; 10 or 11 are scaled up", () => {
  const f = parseFile(appFile({ rows: 12 }));
  const pts = (n) => new Map(f.points.slice(0, n).map((p) => [p.t, p]));
  assert.equal(hourly(pts(9), false).size, 0);
  assert.ok(Math.abs([...hourly(pts(10), false).values()][0].imp - 0.6) < 1e-12);
});

test("plan validation says what is wrong", () => {
  const p = (from, to) => ({ from, to, buy: "30", sell: "5" });
  assert.deepEqual(validate([p("00:00", "24:00")], "Weekdays").errors, []);
  assert.match(validate([p("00:00", "15:00")], "Weekdays").errors[0], /15:00 to 24:00/);
  assert.match(validate([p("00:00", "10:00"), p("11:00", "24:00")], "Weekdays").errors[0], /10:00 to 11:00/);
  assert.match(validate([p("00:00", "12:00"), p("11:00", "24:00")], "Weekdays").errors[0], /overlap between 11:00 and 12:00/);
  assert.match(validate([p("22:00", "02:00")], "Weekdays").errors[0], /Split a period/);
});

test("price of an hour is that of its local midpoint, with weekend prices", () => {
  const wd = validate([{ from: "00:00", to: "17:00", buy: "20", sell: "5" }, { from: "17:00", to: "24:00", buy: "45", sell: "4" }], "w").periods;
  const we = validate([{ from: "00:00", to: "24:00", buy: "25", sell: "5" }], "e").periods;
  const tz = "Australia/Sydney";
  const fri17 = zonedToUtc(2026, 12, 18, 17, 0, tz), fri16 = zonedToUtc(2026, 12, 18, 16, 0, tz), sat17 = zonedToUtc(2026, 12, 19, 17, 0, tz);
  assert.deepEqual(priceOf({ weekday: wd, weekend: we }, fri17, tz), [0.45, 0.04]);
  assert.deepEqual(priceOf({ weekday: wd, weekend: we }, fri16, tz), [0.2, 0.05]);
  assert.deepEqual(priceOf({ weekday: wd, weekend: we }, sat17, tz), [0.25, 0.05]);
  assert.deepEqual(priceOf({ weekday: wd, weekend: null }, sat17, tz), [0.45, 0.04]);
});

test("time zones follow daylight saving", () => {
  const tz = "Australia/Sydney";
  assert.equal(new Date(zonedToUtc(2026, 12, 18, 8, 30, tz)).toISOString(), "2026-12-17T21:30:00.000Z"); // +11
  assert.equal(new Date(zonedToUtc(2026, 7, 1, 8, 30, tz)).toISOString(), "2026-06-30T22:30:00.000Z"); // +10
  assert.equal(localDate(Date.UTC(2026, 11, 17, 13), tz), "2026-12-18");
  assert.equal(longDate(zonedToUtc(2026, 12, 18, 8, 30, tz), tz, true), "18 December 2026, 08:30");
});
