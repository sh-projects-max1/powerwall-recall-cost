import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { step, compute } from "../model.js";

const close = (a, b, msg) => {
  if (a === null || b === null) return assert.equal(a, b, msg);
  assert.ok(Math.abs(a - b) <= 1e-9, `${msg}: ${a} vs ${b}`);
};

// The same six vectors as tests/test_model.py
const VECTORS = [
  [[13.5, 3.0, 1, 27.0, 10, false, 0.20], [10.3085, 0.0, 0.0]],
  [[20.0, -6.0, 1, 27.0, 10, false, 0.20], [25.64, 0.0, 0.0]],
  [[25.0, -6.0, 1, 27.0, 10, false, 0.20], [27.0, 0.0, 3.8723]],
  [[6.0, 4.0, 1, 27.0, 10, false, 0.20], [5.4, 3.436, 0.0]],
  [[10.0, 1.0, 1, 13.5, 5, true, 0.20], [13.5, 4.7234, 0.0]],
  [[13.0, 0.5, 1, 13.5, 5, false, 0.04], [12.4681, 0.0, 0.0]],
];
VECTORS.forEach(([args, want], i) => test(`step vector ${i + 1}`, () => {
  const got = step(...args).map((v) => Math.round(v * 1e4) / 1e4);
  assert.deepEqual(got, want);
}));

const fixture = JSON.parse(readFileSync(new URL("../../tests/fixtures/parity.json", import.meta.url)));
for (const c of fixture.cases) {
  test(`parity with the Python model: ${c.name}`, () => {
    const rows = new Map(c.rows.map(([h, imp, exp, solar, bout, bin, ev]) => [h, { imp, exp, solar, bout, bin, ev }]));
    const prices = new Map(c.prices.map(([h, i, o]) => [h, [i, o]]));
    const res = compute(rows, c.params, c.fault_start, c.now, c.replaced_on, c.tz, prices);
    const want = c.expected;
    for (const k of Object.keys(want)) {
      if (k === "days") continue;
      if (typeof want[k] === "number" || want[k] === null) close(res[k], want[k], k);
      else assert.equal(res[k], want[k], k);
    }
    assert.equal(res.days.length, want.days.length);
    want.days.forEach((d, i) => {
      assert.equal(res.days[i].date, d.date);
      for (const k of Object.keys(d)) if (k !== "date") close(res.days[i][k], d[k], `${d.date} ${k}`);
    });
  });
}
