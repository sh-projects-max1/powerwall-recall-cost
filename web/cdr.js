// Plan lookup from the government's Consumer Data Right price data (AER, Energy Made Easy).
// Network code (listPlans, getPlan) is kept apart from the pure code (plansFor, toTables) so tests need no network.
import { fmtHM } from "./plan.js";
import { localParts } from "./tz.js";

const HOST = "https://cdr.energymadeeasy.gov.au";
const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
const MON_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const cache = new Map();

async function get(url, v) {
  const r = await fetch(url, { headers: { "x-v": v, "x-min-v": "1" } });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

/** All residential-or-not electricity plan summaries of one retailer slug, cached for the session. */
export async function listPlans(slug, onProgress = () => {}) {
  if (cache.has(slug)) return cache.get(slug);
  const items = [];
  let url = `${HOST}/${slug}/cds-au/v1/energy/plans?fuelType=ELECTRICITY&page-size=1000`;
  for (let n = 1; url; n++) {
    const j = await get(url, "1");
    items.push(...j.data.plans);
    onProgress(n, j.meta?.totalPages || n);
    url = j.links?.next || null;
  }
  cache.set(slug, items);
  return items;
}

export const getPlan = (slug, planId) => get(`${HOST}/${slug}/cds-au/v1/energy/plans/${encodeURIComponent(planId)}`, "3");

/** Residential plans of `brand` sold at `postcode`, as [{planId, label}] sorted by label. */
export function plansFor(items, brand, postcode) {
  const hits = items.filter((p) => {
    const g = p.geography || {};
    return p.customerType === "RESIDENTIAL" && p.brand === brand
      && (!g.includedPostcodes?.length || g.includedPostcodes.includes(postcode))
      && !(g.excludedPostcodes || []).includes(postcode);
  }).map((p) => ({ planId: p.planId, label: p.displayName + (p.type === "STANDING" ? " (standing offer)" : ""), dist: (p.geography?.distributors || []).join(", ") }));
  const dup = (list) => list.filter((h) => list.filter((o) => o.label === h.label).length > 1);
  for (const h of dup(hits)) if (h.dist) h.label += " \u2014 " + h.dist;
  for (const h of dup(hits)) h.label += " \u2014 " + h.planId;
  return hits.map(({ planId, label }) => ({ planId, label })).sort((a, b) => a.label.localeCompare(b.label));
}

const TYPES = { SINGLE_RATE: "Single rate", TIME_OF_USE: "Time of use", FLEXIBLE: "Flexible", QUOTA: "Quota" };
/** A plan's tariff type in words, e.g. "Time of use with controlled load"; "" if the plan doesn't say. */
export function planType(detail) {
  const m = (detail.data || detail).electricityContract?.pricingModel || "";
  const base = TYPES[m.replace(/_CONT_LOAD$/, "")];
  return base ? base + (m.endsWith("_CONT_LOAD") ? " with controlled load" : "") : "";
}

// ---- pure conversion -------------------------------------------------------------------------------
/** "HH:MM", "HH:MM:SS" or "HHMM" -> {min, m} (minute of day, minutes part) or null. */
function clock(s) {
  const m = /^(\d{1,2}):?(\d{2})(?::\d{2})?$/.exec(String(s).trim());
  return m ? { min: +m[1] * 60 + +m[2], m: +m[2] } : null;
}

/** A start/end pair as [from, to) minute ranges (an end at :59 means the end of that minute; end <= start wraps). */
function ranges(startTime, endTime, shift) {
  const a = clock(startTime), b = clock(endTime);
  if (!a || !b) return [];
  const s = a.min;
  let e = b.min + (b.m === 59 ? 1 : 0);
  if (e === 0) e = 1440;
  const len = e > s ? e - s : e - s + 1440;
  if (len >= 1440) return [[0, 1440]];
  const s2 = (s + shift + 1440) % 1440, e2 = s2 + len;
  return e2 > 1440 ? [[s2, 1440], [0, e2 - 1440]] : [[s2, e2]];
}

const cents = (u) => Number((Number(u) * 100).toFixed(4));
const fmtMD = (md) => `${md.slice(3, 5)} ${MON_NAMES[+md.slice(0, 2) - 1]}`;
const mdNum = (md) => +md.slice(0, 2) * 100 + +md.slice(3, 5);

function runs(buy, sell) {
  const rows = [];
  for (let m = 0; m < 1440; m++) {
    const b = buy[m] === null ? "" : String(buy[m]), s = String(sell[m] ?? 0);
    const last = rows.at(-1);
    if (last && last.buy === b && last.sell === s) last.end = m + 1;
    else rows.push({ start: m, end: m + 1, buy: b, sell: s });
  }
  return rows.map((r) => ({ from: fmtHM(r.start), to: fmtHM(r.end), buy: r.buy, sell: r.sell }));
}

/**
 * detail: a plan detail response from the API. Returns {weekday, weekend, warnings, source};
 * rows are in the shape setPlan() takes. weekday is null when the plan can't be turned into a table.
 */
export function toTables(detail, { faultMs, tz }) {
  const d = detail.data || detail;
  const c = d.electricityContract || {};
  const warnings = [];
  const source = `${d.brandName} \u2014 ${d.displayName}`;
  const none = (w) => ({ weekday: null, weekend: null, warnings: [w], source });

  const fp = localParts(faultMs, tz);
  const md = fp.m * 100 + fp.d;
  const periods = c.tariffPeriod || [];
  const inSeason = (p) => {
    if (!p.startDate || !p.endDate) return true;
    const a = mdNum(p.startDate), b = mdNum(p.endDate);
    return a <= b ? md >= a && md <= b : md >= a || md <= b;
  };
  const period = periods.find(inSeason) || periods[0];
  if (!period) return none("This plan has no prices listed; type the prices by hand.");
  if (periods.length > 1) {
    warnings.push(`This plan has seasonal prices; the table uses "${period.displayName}"${period.startDate ? ` (${fmtMD(period.startDate)} to ${fmtMD(period.endDate)})` : ""}. Check whether the outage ran into another season.`);
  }

  // The plan states AEST times: in daylight saving the wall clock is ahead of AEST.
  let shift = 0;
  if (c.timeZone === "AEST") {
    const off = (Date.UTC(fp.y, fp.m - 1, fp.d, fp.h, fp.mi) - Math.floor(faultMs / 60000) * 60000) / 60000;
    if (off !== 600) {
      shift = off - 600;
      warnings.push("This plan states its times in AEST, so in daylight saving they shift by an hour.");
    }
  }

  const buy = DAYS.map(() => new Array(1440).fill(null));
  const sell = DAYS.map(() => new Array(1440).fill(null));
  const paint = (grid, days, wins, price, overwrite) => {
    for (const day of days) {
      const i = DAYS.indexOf(day);
      if (i < 0) continue;
      for (const [s, e] of wins) for (let m = s; m < e; m++) if (overwrite || grid[i][m] === null) grid[i][m] = price;
    }
  };
  const tier = (name, rates, what) => {
    if (rates.length > 1) {
      const v = rates[0].volume ? `first ${rates[0].volume} kWh a day` : "first block";
      warnings.push(`${name}: ${v} at ${cents(rates[0].unitPrice)} c, then ${cents(rates[1].unitPrice)} c; the table uses ${cents(rates[0].unitPrice)} c.`);
    } else if (what === "sell" && rates[0].volume) {
      warnings.push(`${name}: feed-in is paid at ${cents(rates[0].unitPrice)} c for only the first ${rates[0].volume} kWh a day; the table uses it for all exports in that window.`);
    }
  };

  if (period.rateBlockUType === "singleRate") {
    const r = period.singleRate.rates;
    tier(period.singleRate.displayName || d.displayName, r);
    paint(buy, DAYS, [[0, 1440]], cents(r[0].unitPrice), true);
  } else if (period.rateBlockUType === "timeOfUseRates") {
    for (const e of period.timeOfUseRates) {
      tier(e.displayName || e.type || d.displayName, e.rates);
      const price = cents(e.rates[0].unitPrice);
      for (const w of e.timeOfUse) paint(buy, w.days, ranges(w.startTime, w.endTime, shift), price, true);
    }
  } else return { weekday: null, weekend: null, warnings: [...warnings, "This plan is priced by demand; type the prices by hand."], source };

  const fit = (c.solarFeedInTariff || []).filter((f) => f.scheme !== "PREMIUM");
  if (fit.length > 1) warnings.push("This plan lists more than one feed-in rate; the table uses the first that applies at each time.");
  for (const f of fit) {
    const name = f.displayName || "Feed-in";
    if (f.tariffUType === "singleTariff") {
      tier(name, f.singleTariff.rates, "sell");
      paint(sell, DAYS, [[0, 1440]], cents(f.singleTariff.rates[0].unitPrice), false);
    } else {
      for (const t of f.timeVaryingTariffs || []) {
        tier(name, t.rates, "sell");
        for (const w of t.timeVariations || []) paint(sell, w.days, ranges(w.startTime, w.endTime, shift), cents(t.rates[0].unitPrice), false);
      }
    }
  }

  const tbl = DAYS.map((_, i) => JSON.stringify(runs(buy[i], sell[i])));
  if (tbl.slice(1, 5).some((t) => t !== tbl[0])) warnings.push("Prices differ between weekdays; the table uses Monday's.");
  if (tbl[6] !== tbl[5]) warnings.push("Sunday's prices differ from Saturday's; the weekend table uses Saturday's.");
  const weekday = JSON.parse(tbl[0]);
  const weekend = tbl[5] === tbl[0] ? null : JSON.parse(tbl[5]);

  const names = (c.discounts || []).map((x) => x.displayName).filter(Boolean);
  if (c.discounts?.length) warnings.push(`This plan has discounts (${names.join(", ") || "see the plan"}); the table uses prices before discounts.`);
  if (periods.some((p) => p.demandCharges?.length)) warnings.push("This plan has demand charges, which the estimate leaves out.");
  const from = d.effectiveFrom ? new Date(d.effectiveFrom) : null;
  warnings.push(`These are the plan's prices today${from ? ` (from ${from.getUTCDate()} ${MON_NAMES[from.getUTCMonth()]} ${from.getUTCFullYear()})` : ""}. If you paid different prices during the outage, edit the table.`);
  return { weekday, weekend, warnings, source };
}
