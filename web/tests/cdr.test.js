import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { planType, plansFor, toTables } from "../cdr.js";
import { validate } from "../plan.js";
import { zonedToUtc } from "../tz.js";

const fx = (n) => JSON.parse(readFileSync(new URL(`./fixtures/cdr/${n}.json`, import.meta.url)));
const SYD = "Australia/Sydney";
const at = (y, m, d, tz = SYD) => ({ faultMs: zonedToUtc(y, m, d, 10, 0, tz), tz });
const TODAY = /^These are the plan's prices today \(from .*\)\. If you paid different prices during the outage, edit the table\.$/;

// A small synthetic plan for the time-parsing rules.
const synth = (buyWindows, extra = {}) => ({ data: {
  brandName: "Test", displayName: "T", effectiveFrom: "2026-01-01T00:00:00Z",
  electricityContract: { timeZone: "LOCAL", tariffPeriod: [{ rateBlockUType: "timeOfUseRates", timeOfUseRates: buyWindows.map(([s, e, p, days]) => ({
    type: "PEAK", rates: [{ unitPrice: p }], timeOfUse: [{ days: days || ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"], startTime: s, endTime: e }] })) }], ...extra },
} });

test("GloBird FOUR4FREE (Ausgrid): exact rows and warnings", () => {
  const t = toTables(fx("globird_four4free"), at(2026, 12, 10));
  assert.deepEqual(t.weekday, [
    { from: "00:00", to: "11:00", buy: "34", sell: "0" },
    { from: "11:00", to: "15:00", buy: "0", sell: "0" },
    { from: "15:00", to: "16:00", buy: "34", sell: "0" },
    { from: "16:00", to: "23:00", buy: "51", sell: "8" },
    { from: "23:00", to: "24:00", buy: "34", sell: "0" },
  ]);
  assert.equal(t.weekend, null);
  assert.equal(t.source, "Globird Energy \u2014 FOUR4FREE Residential (Flexible Rate)-Ausgrid");
  assert.equal(t.warnings.length, 5);
  assert.equal(t.warnings[0], "Off Peak Usage: first 30 kWh a day at 0 c, then 20 c; the table uses 0 c.");
  assert.equal(t.warnings[1], "This plan lists more than one feed-in rate; the table uses the first that applies at each time.");
  assert.match(t.warnings[2], /feed-in is paid at 8 c for only the first 30 kWh a day/);
  assert.equal(t.warnings[3], "This plan has discounts (Direct Debit Discount, Pay-on-time Discount); the table uses prices before discounts.");
  assert.match(t.warnings[4], TODAY);
  assert.match(t.warnings[4], /from 30 Nov 2026/);
  assert.deepEqual(validate(t.weekday, "Weekdays").errors, []);
});

test("single rate plan: one all-day row", () => {
  const t = toTables(fx("single_erc"), at(2026, 12, 10));
  assert.deepEqual(t.weekday, [{ from: "00:00", to: "24:00", buy: "33.5942", sell: "0" }]);
  assert.equal(t.weekend, null);
  assert.equal(t.warnings.length, 1);
});

test("seasonal plan: warns and picks the season of the fault date", () => {
  const d = fx("seasonal_alinta");
  const summer = toTables(d, at(2026, 12, 10)), winter = toTables(d, at(2026, 7, 10));
  assert.match(summer.warnings[0], /^This plan has seasonal prices; the table uses "Usage Charges" \(01 Nov to 31 Mar\)\. Check whether/);
  assert.match(winter.warnings[0], /^This plan has seasonal prices; the table uses ".*" \(\d\d \w{3} to \d\d \w{3}\)/);
  assert.notEqual(summer.warnings[0], winter.warnings[0]);
  assert.ok(summer.warnings.some((w) => /demand charges, which the estimate leaves out/.test(w)));
});

test("weekend prices that differ give a weekend table", () => {
  const t = toTables(fx("weekend_next"), at(2026, 12, 10));
  assert.equal(t.weekday.length, 3);
  assert.deepEqual(t.weekend, [{ from: "00:00", to: "24:00", buy: "20.41", sell: "0.1" }]);
  assert.equal(t.warnings.length, 1);
});

test("AEST plan: times shift an hour in daylight saving and not in winter or Brisbane", () => {
  const d = fx("aest_engie_tou");
  const summer = toTables(d, at(2026, 12, 10)), winter = toTables(d, at(2026, 6, 10)), bne = toTables(d, at(2026, 12, 10, "Australia/Brisbane"));
  assert.match(summer.warnings[0], /states its times in AEST, so in daylight saving they shift by an hour/);
  assert.equal(winter.warnings.length, 1);
  assert.deepEqual(winter.weekday, bne.weekday);
  // every boundary moves one hour later in summer
  assert.deepEqual(summer.weekday.slice(1).map((r) => r.from), winter.weekday.slice(1).map((r) => `${String((+r.from.slice(0, 2) + 1) % 24).padStart(2, "0")}:00`));
});

test("times: :59 ends, HHMM, HH:MM:SS, 00:00 end and a window across midnight", () => {
  const t = toTables(synth([["22:00:00", "0659", "0.10"], ["0700", "21:59", "0.30"], ["22:00", "22:00", "0.99", []]]), at(2026, 12, 10));
  assert.deepEqual(t.weekday.map((r) => [r.from, r.to, r.buy]), [["00:00", "07:00", "10"], ["07:00", "22:00", "30"], ["22:00", "24:00", "10"]]);
  assert.deepEqual(toTables(synth([["00:00", "00:00", "0.05"]]), at(2026, 12, 10)).weekday, [{ from: "00:00", to: "24:00", buy: "5", sell: "0" }]);
  assert.deepEqual(toTables(synth([["16:00", "00:00", "0.05"]]), at(2026, 12, 10)).weekday[1], { from: "16:00", to: "24:00", buy: "5", sell: "0" });
});

test("gaps in buy prices become empty rows for validate() to flag; weekdays that differ warn", () => {
  const t = toTables(synth([["00:00", "11:59", "0.10"], ["12:00", "23:59", "0.20", ["MON", "SAT", "SUN"]]]), at(2026, 12, 10));
  assert.equal(t.weekday.at(-1).buy, "20");
  assert.ok(t.warnings.includes("Prices differ between weekdays; the table uses Monday's."));
  assert.ok(t.warnings.includes("Sunday's prices differ from Saturday's; the weekend table uses Saturday's.") === false);
  const gap = toTables(synth([["00:00", "11:59", "0.10"]]), at(2026, 12, 10));
  assert.equal(gap.weekday[1].buy, "");
  assert.match(validate(gap.weekday, "Weekdays").errors[0], /enter a buy price/);
});

test("premium feed-in schemes are skipped; a single feed-in rate covers the day", () => {
  const t = toTables(synth([["00:00", "23:59", "0.10"]], { solarFeedInTariff: [
    { scheme: "PREMIUM", tariffUType: "singleTariff", singleTariff: { rates: [{ unitPrice: "0.60" }] } },
    { scheme: "OTHER", tariffUType: "singleTariff", singleTariff: { rates: [{ unitPrice: "0.05" }] } }] }), at(2026, 12, 10));
  assert.deepEqual(t.weekday, [{ from: "00:00", to: "24:00", buy: "10", sell: "5" }]);
  assert.equal(t.warnings.length, 1);
});

test("a plan priced only by demand returns no tables", () => {
  const d = synth([]);
  d.data.electricityContract.tariffPeriod[0] = { rateBlockUType: "demandCharges" };
  const t = toTables(d, at(2026, 12, 10));
  assert.equal(t.weekday, null);
  assert.ok(t.warnings.includes("This plan is priced by demand; type the prices by hand."));
});

test("plansFor: postcode in/out, excluded, brand, residential only, duplicate labels", () => {
  const p = (planId, displayName, o = {}) => ({ planId, displayName, brand: "b", customerType: "RESIDENTIAL", type: "MARKET",
    geography: { distributors: ["Ausgrid"], includedPostcodes: ["2000", "2250"] }, ...o });
  const items = [
    p("1", "Zeta"), p("2", "Alpha", { geography: { distributors: ["X"], includedPostcodes: ["3000"] } }),
    p("3", "Open"), // set below: no postcode list at all
    p("4", "Excl", { geography: { distributors: ["Ausgrid"], includedPostcodes: ["2000"], excludedPostcodes: ["2000"] } }),
    p("5", "Other brand", { brand: "c" }), p("6", "Biz", { customerType: "BUSINESS" }),
    p("7", "Same"), p("8", "Same", { geography: { distributors: ["Endeavour"], includedPostcodes: ["2000"] } }),
    p("9", "Dup"), p("10", "Dup"), p("11", "Basic", { type: "STANDING" }),
  ];
  items[2].geography = { distributors: ["Ausgrid"] };
  assert.deepEqual(plansFor(items, "b", "2000").map((x) => x.label), [
    "Basic (standing offer)", "Dup \u2014 Ausgrid \u2014 10", "Dup \u2014 Ausgrid \u2014 9", "Open", "Same \u2014 Ausgrid", "Same \u2014 Endeavour", "Zeta"]);
  assert.deepEqual(plansFor(items, "b", "3000").map((x) => x.planId), ["2", "3"]);
  assert.deepEqual(plansFor(items, "c", "2000").map((x) => x.planId), ["5"]);
});

test("planType names the tariff type in words", () => {
  assert.equal(planType({ data: { electricityContract: { pricingModel: "TIME_OF_USE_CONT_LOAD" } } }), "Time of use with controlled load");
  assert.equal(planType({ electricityContract: { pricingModel: "SINGLE_RATE" } }), "Single rate");
  assert.equal(planType({ data: { electricityContract: {} } }), "");
});
