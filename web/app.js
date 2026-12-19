// The page: reads files, takes the form, runs the model, offers the report. Everything stays in the browser.
import { CALIBRATION_HOURS, compute, walk } from "./model.js";
import { getPlan, listPlans, planType, plansFor, toTables } from "./cdr.js";
import { hourly, parseFile } from "./parse.js";
import { fmtHM, priceOf, validate } from "./plan.js";
import { RETAILERS } from "./retailers.js";
import { makeCsv, makePdf } from "./report.js";
import { HOUR_MS, localDate, longDate, zonedToUtc } from "./tz.js";

const $ = (id) => document.getElementById(id);
const STORE = "powerwall-recall-cost-form-v1";
const FIELDS = ["units_total", "units_recalled", "fault_start", "replaced_on", "reserve", "tz", "kwh_per_unit",
  "kw_per_unit", "grid_charge_below", "postcode"]; // retailer isn't kept: its plans aren't loaded after a reload // claim details are not remembered
const points = new Map(); // 5-minute energy points from every file, by time, so a repeated day counts once
const kinds = new Set();
let hasEv = false;
let current = null; // the last result, for the download buttons
let filled = null; // {source, planId, at, edited}: set when the tables were filled by the plan lookup

function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) e[k] = v;
  e.append(...kids);
  return e;
}

// ---- plan tables -------------------------------------------------------------------------------
function addPeriod(box, p = { from: "00:00", to: "24:00", buy: "", sell: "" }) {
  const n = box.children.length + 1;
  const field = (key, label, extra) => {
    const id = `${box.id}-${n}-${key}-${Math.random().toString(36).slice(2, 6)}`;
    return h("div", {}, h("label", { htmlFor: id }, label),
      h("input", { id, type: "text", value: p[key], inputMode: key === "from" || key === "to" ? "numeric" : "decimal", placeholder: extra, className: key }));
  };
  const row = h("div", { className: "row" }, field("from", "From (HH:MM)", "00:00"), field("to", "To (HH:MM)", "24:00"),
    field("buy", "Buy, c/kWh", "e.g. 30"), field("sell", "Sell, c/kWh", "e.g. 5"),
    h("button", { type: "button", className: "remove", textContent: "Remove" }));
  row.querySelector(".remove").addEventListener("click", () => { row.remove(); if (filled) filled.edited = true; saveAndCalc(); });
  box.append(row);
}
const readPlan = (box) => [...box.children].map((r) => Object.fromEntries(["from", "to", "buy", "sell"].map((k) => [k, r.querySelector("." + k).value])));
function setPlan(box, rows) { box.replaceChildren(); (rows.length ? rows : [undefined]).forEach((r) => addPeriod(box, r)); }

// ---- files -------------------------------------------------------------------------------------
async function load(fileList) {
  const problems = [];
  for (const f of fileList) {
    try {
      const parsed = parseFile(await f.text());
      for (const p of parsed.points) points.set(p.t, p);
      kinds.add(parsed.kind);
      hasEv = hasEv || parsed.hasEv;
    } catch (e) {
      problems.push(`${f.name}: ${e.message}`);
    }
  }
  const box = $("data-error");
  box.hidden = !problems.length;
  box.replaceChildren(...problems.flatMap((p) => [p, h("br")]).slice(0, -1));
  saveAndCalc();
}

// ---- form --------------------------------------------------------------------------------------
function localToUtc(value, tz) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  return m ? zonedToUtc(+m[1], +m[2], +m[3], +m[4], +m[5], tz) : null;
}

function gather() {
  const errors = [];
  const tz = $("tz").value;
  const num = (id, label, min, max) => {
    const v = $(id).value === "" ? NaN : Number($(id).value);
    if (Number.isNaN(v) || v < min || (max !== undefined && v > max)) errors.push(`${label} must be a number${max !== undefined ? ` from ${min} to ${max}` : ` of at least ${min}`}.`);
    return v;
  };
  const total = num("units_total", "Powerwall 2 units at the site", 1, 20);
  const recalled = num("units_recalled", "Units recalled", 1, 20);
  if (recalled > total) errors.push("Units recalled cannot be more than the units at the site.");
  const reserve = num("reserve", "Backup reserve", 0, 100);
  const kwh = num("kwh_per_unit", "kWh per unit", 1);
  const kw = num("kw_per_unit", "kW per unit", 0.5);
  const gc = Number($("grid_charge_below").value);
  if (Number.isNaN(gc) || $("grid_charge_below").value === "") errors.push("The grid-charge price must be a number (0.00 is the usual choice).");
  const fault = localToUtc($("fault_start").value, tz);
  if (fault === null) errors.push("Enter the date and time the Powerwall went out of service.");
  const replaced = localToUtc($("replaced_on").value, tz);
  if (replaced !== null && fault !== null && replaced <= fault) errors.push("The replacement date must be after the out-of-service date.");

  const plan = { weekday: null, weekend: null };
  for (const [key, id, label] of [["weekday", "plan-weekday", "Weekdays"], ["weekend", "plan-weekend", "Weekends"]]) {
    const err = $(id + "-error");
    err.hidden = true;
    if (key === "weekend" && !$("weekend_on").checked) continue;
    const v = validate(readPlan($(id)), label);
    err.hidden = !v.errors.length;
    err.replaceChildren(...v.errors.flatMap((e) => [e, h("br")]).slice(0, -1));
    if (v.errors.length) errors.push(`The ${label.toLowerCase()} electricity plan needs fixing (see section 3).`);
    plan[key] = v.periods;
  }
  return { errors, tz, fault, replaced, plan, params: { units_total: total, units_recalled: recalled, kwh_per_unit: kwh, kw_per_unit: kw, reserve: reserve / 100, reserve_pct: reserve, grid_charge_below: gc, has_ev: hasEv } };
}

const planLines = (plan) => [["Weekdays", plan.weekday], ["Saturday and Sunday", plan.weekend]].filter(([, p]) => p)
  .flatMap(([name, rows]) => rows.map((r) => `${name} ${fmtHM(r.from)}-${fmtHM(r.to)}: buy ${r.buy} c/kWh, sell ${r.sell} c/kWh`));

function describeData(tz, firstHour) {
  const dates = [...new Set([...points.keys()].map((t) => localDate(t, tz)))].sort();
  const box = h("div");
  if (!dates.length) return { box, days: 0 };
  box.append(h("p", {}, `Loaded ${dates.length} day${dates.length === 1 ? "" : "s"} of data, ${dates[0]} to ${dates.at(-1)} (${[...kinds].map((k) => (k === "app" ? "Tesla app files" : "history file")).join(" and ")}).`));
  if (kinds.has("app") && !kinds.has("helper")) box.append(h("p", { className: "hint" }, "Tesla app files are slightly less exact than the helper script's file."));
  if (firstHour !== null) {
    const have = new Set(dates);
    const missing = [];
    for (let t = firstHour - CALIBRATION_HOURS * HOUR_MS; localDate(t, tz) <= dates.at(-1); t += 24 * HOUR_MS) if (!have.has(localDate(t, tz))) missing.push(localDate(t, tz));
    if (missing.length) box.append(h("p", { className: "warn" }, `Days with no data (${missing.length}): ${missing.slice(0, 20).join(", ")}${missing.length > 20 ? " and more" : ""}. Add them if you can.`));
  }
  return { box, days: dates.length };
}

function recalc() {
  const g = gather();
  const out = $("result"), fe = $("form-error");
  fe.hidden = !g.errors.length;
  fe.replaceChildren(...g.errors.flatMap((e) => [e, h("br")]).slice(0, -1));
  current = null;
  $("dl-pdf").disabled = $("dl-csv").disabled = true;
  const first = g.fault === null ? null : walk(g.fault, 0, null).first;
  const { box, days } = describeData(g.tz, first);
  $("loaded").replaceChildren(box);
  if (!days) return out.replaceChildren(h("p", {}, "Add your Tesla files above to see the result."));
  if (g.errors.length) return out.replaceChildren(h("p", {}, "Fix the points above to see the result."));

  const rows = hourly(points, hasEv);
  const lastT = Math.max(...[...points.keys()]);
  const now = Math.min(Date.now(), lastT + 300000);
  if (g.fault >= now) return out.replaceChildren(h("p", { className: "error" }, "The out-of-service time is after the last data loaded. Check the date, or add later days."));
  const w = walk(g.fault, now, g.replaced);
  const prices = new Map();
  for (let t = w.start; t < w.end; t += HOUR_MS) prices.set(t, priceOf(g.plan, t, g.tz));
  const res = compute(rows, g.params, g.fault, now, g.replaced, g.tz, prices);

  let calHours = 0;
  for (let t = w.calStart; t < w.first; t += HOUR_MS) if (rows.has(t)) calHours++;
  const dl = h("dl");
  const add = (k, v, big) => dl.append(h("dt", {}, k), h("dd", { className: big ? "big" : "" }, v));
  add("Extra electricity cost", `${res.net.toFixed(2)} AUD`, true);
  add("Extra energy from the grid", `${res.extra_kwh.toFixed(1)} kWh`);
  if (res.ev_cost !== null) add("Of which charging the EV", `${res.ev_cost.toFixed(2)} AUD (before the model-check adjustment)`);
  add("Days counted", res.counted_days.toFixed(1));
  add("Hours skipped (no data)", String(res.skipped_hours));
  const check = res.calibrated
    ? h("p", {}, `Model check: over ${res.calibration_days.toFixed(0)} days before the fault the model's grid cost was ${res.calibration_model_cost.toFixed(2)} AUD against a real ${res.calibration_actual_cost.toFixed(2)} AUD. The difference of ${res.bias_per_day.toFixed(2)} AUD a day was taken off (gross ${res.gross.toFixed(2)} AUD).`)
    : h("p", { className: "warn" }, `Not calibrated: only ${(calHours / 24).toFixed(1)} of the 14 days before the fault have data (at least 3 are needed). The model cannot be checked against your healthy batteries, so no correction was made and the estimate is less certain. Add the missing days before the fault if you can.`);
  const cov = res.calibrated && calHours < CALIBRATION_HOURS - 24 ? h("p", { className: "hint" }, `The 14 days before the fault are partly covered (${(calHours / 24).toFixed(1)} days).`) : null;
  out.replaceChildren(dl, check, ...(cov ? [cov] : []));

  const kinds2 = [...kinds];
  current = {
    res,
    meta: {
      tz: g.tz, fault_start: g.fault, replaced_on: g.replaced, today: Date.now(), units_total: g.params.units_total,
      units_recalled: g.params.units_recalled, reserve: g.params.reserve_pct, kwh_per_unit: g.params.kwh_per_unit,
      kw_per_unit: g.params.kw_per_unit, grid_charge_below: g.params.grid_charge_below,
      data_line: kinds2.length === 1 && kinds2[0] === "helper" ? "Tesla history file" : kinds2.includes("helper") ? `Tesla app exports (${days} days) and a Tesla history file` : `Tesla app exports (${days} days)`,
      plan_lines: planLines(g.plan),
      plan_source: filled && { source: filled.source, plan_id: filled.planId, looked_up: filled.at, edited: filled.edited },
      owner_name: $("owner_name").value.trim(), site_address: $("site_address").value.trim(),
      serials: $("serials").value.trim(), tesla_ref: $("tesla_ref").value.trim(),
    },
  };
  $("dl-pdf").disabled = $("dl-csv").disabled = false;
}

function download(blob, name) {
  const a = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
const stem = () => `powerwall-recall-${localDate(Date.now(), $("tz").value)}`;
$("dl-pdf").addEventListener("click", () => current && download(new Blob([makePdf(window.jspdf.jsPDF, current.res, current.meta)], { type: "application/pdf" }), stem() + ".pdf"));
$("dl-csv").addEventListener("click", () => current && download(new Blob([makeCsv(current.res)], { type: "text/csv" }), stem() + ".csv"));

// ---- remembering the form (never the data) -----------------------------------------------------
function save() {
  try {
    localStorage.setItem(STORE, JSON.stringify({
      fields: Object.fromEntries(FIELDS.map((f) => [f, $(f).value])), weekend_on: $("weekend_on").checked,
      weekday: readPlan($("plan-weekday")), weekend: readPlan($("plan-weekend")), filled,
    }));
  } catch { /* storage blocked: the page still works */ }
}
function restore() {
  try {
    const s = JSON.parse(localStorage.getItem(STORE) || "null");
    if (!s) return false;
    for (const f of FIELDS) if (s.fields?.[f] !== undefined) $(f).value = s.fields[f];
    $("weekend_on").checked = !!s.weekend_on;
    filled = s.filled || null;
    if (filled) setStatus(`Prices filled from ${filled.source}. To pick a different plan, choose your retailer.`);
    setPlan($("plan-weekday"), s.weekday || []);
    setPlan($("plan-weekend"), s.weekend || []);
    return true;
  } catch { return false; }
}
let timer;
function saveAndCalc() { save(); clearTimeout(timer); timer = setTimeout(recalc, 250); }

// ---- plan lookup (Energy Made Easy) ------------------------------------------------------------
let items = [], detail = null, detailFor = null;
const setStatus = (t) => { $("find-status").textContent = t; };
for (const r of RETAILERS) $("retailer").append(h("option", { value: r.slug + "|" + r.brand, textContent: r.name }));
const chosen = () => RETAILERS.find((r) => r.slug + "|" + r.brand === $("retailer").value);

function showPlans() {
  const r = chosen(), pc = $("postcode").value.trim(), sel = $("plan-pick");
  sel.replaceChildren(h("option", { value: "", textContent: "Choose a plan" }));
  sel.disabled = true;
  detail = null;
  $("use-plan").disabled = true;
  if (!r || !items.length) return;
  if (!/^\d{4}$/.test(pc)) return setStatus("Enter your 4-digit postcode to see your plans.");
  const plans = plansFor(items, r.brand, pc);
  if (!plans.length) return setStatus(`No residential plans from ${r.name} for postcode ${pc}`);
  sel.append(...plans.map((p) => h("option", { value: p.planId, textContent: p.label })));
  sel.disabled = false;
  setStatus(`${plans.length} plan${plans.length === 1 ? "" : "s"} for ${pc}`);
}

async function pickRetailer() {
  const r = chosen();
  items = [];
  if (!r) { showPlans(); return setStatus(""); }
  setStatus(`Loading ${r.name}'s plans\u2026`);
  try {
    items = await listPlans(r.slug, (n, of) => { if (chosen() === r) setStatus(`Loading ${r.name}'s plans (${n} of ${of})\u2026`); });
  } catch (e) {
    if (chosen() === r) { showPlans(); setStatus(`Couldn't reach Energy Made Easy (${e.message}). You can still type your prices below.`); }
    return;
  }
  if (chosen() === r) showPlans();
}

async function pickPlan() {
  const r = chosen(), id = $("plan-pick").value;
  detail = null;
  $("use-plan").disabled = true;
  if (!id) return;
  setStatus("Loading the plan\u2026");
  try {
    const d = await getPlan(r.slug, id);
    if ($("plan-pick").value !== id) return;
    detail = d;
    detailFor = id;
    $("use-plan").disabled = false;
    // Same-named plans differ by tariff type (and controlled load), so say which this one is.
    const type = planType(d), same = $("plan-pick").selectedOptions[0].textContent.endsWith(id);
    setStatus((type ? `${type} plan.` : "") + (same ? " Plans with this name differ by type: pick the one that matches your bill." : ""));
  } catch (e) {
    if ($("plan-pick").value === id) setStatus(`Couldn't reach Energy Made Easy (${e.message}). You can still type your prices below.`);
  }
}

function usePlan() {
  const fault = localToUtc($("fault_start").value, $("tz").value);
  const t = toTables(detail, { faultMs: fault ?? Date.now(), tz: $("tz").value });
  $("find-warnings").replaceChildren(...t.warnings.map((w) => h("li", {}, w)));
  $("find-warnings").hidden = false;
  if (!t.weekday) return;
  setPlan($("plan-weekday"), t.weekday);
  setPlan($("plan-weekend"), t.weekend || []);
  $("weekend_on").checked = t.weekend !== null;
  $("weekend-block").hidden = t.weekend === null;
  filled = { source: t.source, planId: detailFor, at: Date.now(), edited: false };
  setStatus(`Prices filled from ${t.source}.`);
  saveAndCalc();
}
$("postcode").addEventListener("input", showPlans);
$("retailer").addEventListener("change", pickRetailer);
$("plan-pick").addEventListener("change", pickPlan);
$("use-plan").addEventListener("click", usePlan);

// ---- wiring ------------------------------------------------------------------------------------
if (!restore()) { setPlan($("plan-weekday"), []); setPlan($("plan-weekend"), []); }
$("weekend-block").hidden = !$("weekend_on").checked;
$("weekend_on").addEventListener("change", () => { $("weekend-block").hidden = !$("weekend_on").checked; if (filled) filled.edited = true; saveAndCalc(); });
$("add-weekday").addEventListener("click", () => { addPeriod($("plan-weekday"), { from: "", to: "", buy: "", sell: "" }); if (filled) filled.edited = true; });
$("add-weekend").addEventListener("click", () => { addPeriod($("plan-weekend"), { from: "", to: "", buy: "", sell: "" }); if (filled) filled.edited = true; });
document.addEventListener("input", (e) => {
  if (filled && e.target.closest(".plan")) filled.edited = true;
  if (e.target.closest("main") && e.target.id !== "files") saveAndCalc();
});
document.addEventListener("change", (e) => { if (e.target.tagName === "SELECT") saveAndCalc(); });
$("files").addEventListener("change", (e) => { load([...e.target.files]); e.target.value = ""; });
const drop = $("drop");
for (const ev of ["dragenter", "dragover"]) drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); });
for (const ev of ["dragleave", "drop"]) drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); });
drop.addEventListener("drop", (e) => load([...e.dataTransfer.files]));
$("forget").addEventListener("click", (e) => { e.preventDefault(); try { localStorage.removeItem(STORE); } catch { /* ignore */ } location.reload(); });
recalc();
