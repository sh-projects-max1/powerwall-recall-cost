// The claim report: a PDF and a CSV, laid out like custom_components/powerwall_recall_cost/report.py.
import { localParts, longDate } from "./tz.js";
import { VERSION } from "./version.js";

export const COLUMNS = ["Date", "Actual import kWh", "Healthy import kWh", "Actual export kWh",
  "Healthy export kWh", "Extra cost", "EV share"];
const CUR = "AUD";
const shortDate = (ms, tz) => { const p = localParts(ms, tz); return `${p.d} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][p.m - 1]} ${p.y}`; };

/** Core PDF fonts are latin-1 only: swap the common typographic characters, replace the rest with "?". */
export function l1(text) {
  const swaps = { "\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u2192": ">", "\u00a0": " " };
  return String(text).replace(/[^\x00-\xff]/g, (c) => swaps[c] ?? "?");
}

export const tableRows = (res) => res.days.map((d) => [d.date, ...[d.imp, d.m_imp, d.exp, d.m_exp, d.extra_cost, d.ev_cost].map((v) => v.toFixed(2))]);

const csvCell = (v) => (/[",\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
export const makeCsv = (res) => [COLUMNS, ...tableRows(res)].map((r) => r.map(csvCell).join(",") + "\r\n").join("");

/** meta: tz, fault_start/replaced_on/today (ms), units_*, reserve (%), kwh_per_unit, kw_per_unit, grid_charge_below,
 *  data_line, plan_lines[], plan_source ({source, plan_id, looked_up, edited} or absent), owner_name, site_address, serials, tesla_ref. Returns an ArrayBuffer. */
export function makePdf(jsPDF, res, meta) {
  const pdf = new jsPDF({ unit: "mm", format: "a4" });
  const M = 10, W = 190, BOTTOM = 282;
  let y = M;
  const adj = res.bias_per_day * res.counted_hours / 24;
  const para = (text, size = 10, style = "") => {
    pdf.setFont("helvetica", { B: "bold", I: "italic" }[style] || "normal").setFontSize(size);
    for (const line of pdf.splitTextToSize(l1(text), W)) {
      if (y + 5 > BOTTOM) { pdf.addPage(); y = M; }
      pdf.text(line, M, y + 3.5); // fpdf draws from the top of a 5 mm line, jsPDF from the baseline
      y += 5;
    }
  };
  const head = (text) => { y += 3; para(text, 12, "B"); };

  para("Powerwall recall: extra electricity cost", 18, "B");
  y += 2;
  const claim = [["Name", meta.owner_name], ["Site address", meta.site_address],
    ["Recalled serial number(s)", meta.serials], ["Tesla reference", meta.tesla_ref]];
  if (claim.some(([, v]) => v)) {
    head("Claim details");
    for (const [k, v] of claim) if (v) para(`${k}: ${v}`);
  }

  head("Site summary");
  const back = meta.replaced_on != null ? `replaced on ${longDate(meta.replaced_on, meta.tz)}` : `still out as of ${longDate(meta.today, meta.tz)}`;
  for (const line of [`Powerwall 2 units at the site: ${meta.units_total}`, `Units recalled: ${meta.units_recalled}`,
    `Out of service from: ${longDate(meta.fault_start, meta.tz, true)}`, `Replaced: ${back}`,
    `Backup reserve: ${+meta.reserve}%`, `Currency: ${CUR}`, `Data: ${meta.data_line}`]) para(line);

  head("Headline figures");
  para(`Extra electricity cost: ${res.net.toFixed(2)} ${CUR}`, 11, "B");
  para(`Extra energy taken from the grid: ${res.extra_kwh.toFixed(1)} kWh`);
  if (res.ev_cost !== null) para(`Of which from charging the EV: ${res.ev_cost.toFixed(2)} ${CUR} (before the model-check adjustment)`);
  para(`Days counted: ${res.counted_days.toFixed(1)}`);
  if (res.skipped_hours) para(`Hours with missing data, not counted: ${res.skipped_hours}`);

  head("How this was worked out");
  para("Every hour, the house's real solar and electricity use were run through a model of the same site " +
    "with all its Powerwall 2 batteries working. The model charges from spare solar, covers the house " +
    "in the evening, and keeps the backup reserve. The extra cost is what the site really paid the grid " +
    "minus what the model says it would have paid, priced at the rates of the electricity plan entered. " +
    "A model of a whole site is never perfect, so it was first run on the 14 days " +
    "before the fault, when the batteries were healthy, and its average daily error was taken off the total.");

  head("Model check");
  if (res.calibrated) {
    para(`Over the ${res.calibration_days.toFixed(0)} days before the fault the model's grid cost was ` +
      `${res.calibration_model_cost.toFixed(2)} ${CUR} and the real cost was ${res.calibration_actual_cost.toFixed(2)} ${CUR}. ` +
      `The difference, ${res.bias_per_day.toFixed(2)} ${CUR} per day, was subtracted from the total ` +
      `(gross ${res.gross.toFixed(2)} ${CUR}, adjustment ${adj.toFixed(2)} ${CUR}).`);
  } else {
    para("There was not enough data before the fault (fewer than 3 days) to check the model, so " +
      "no adjustment was made. The estimate is less certain.");
  }

  head("Assumptions");
  for (const line of [`Each Powerwall 2: ${+meta.kwh_per_unit} kWh and ${+meta.kw_per_unit} kW.`,
    "94% efficiency each way, with charging slowing above 82% full.",
    meta.plan_source
      ? `Prices from Energy Made Easy: ${meta.plan_source.source} (plan ${meta.plan_source.plan_id}), looked up ${shortDate(meta.plan_source.looked_up, meta.tz)}${meta.plan_source.edited ? ", then edited by hand" : ""}. Each hour is priced at its middle (half past):`
      : "Prices are those of the electricity plan entered, each hour priced at its middle (half past):",
    ...meta.plan_lines.map((l) => "   " + l),
    `The model charges from the grid in hours where power costs ${+meta.grid_charge_below} ${CUR}/kWh or less.`,
    "Energy data is hourly, added up from 5-minute readings in the Tesla files."]) para(line.startsWith("   ") ? line : "- " + line);

  y += 4;
  para(`An estimate made by Powerwall Recall Cost web page ${VERSION}, ${longDate(meta.today, meta.tz)}. ` +
    "Not affiliated with or endorsed by Tesla.", 8, "I");

  pdf.addPage();
  y = M;
  para("Day by day", 14, "B");
  y += 2;
  const sum = (f) => res.days.reduce((a, d) => a + f(d), 0).toFixed(2);
  const rows = [...tableRows(res), ["Total", sum((d) => d.imp), sum((d) => d.m_imp), sum((d) => d.exp),
    sum((d) => d.m_exp), sum((d) => d.extra_cost), sum((d) => d.ev_cost)]];
  const widths = [22, 16, 16, 16, 16, 14, 14].map((w) => w * W / 114);
  const row = (cellsText, bold) => {
    pdf.setFont("helvetica", bold ? "bold" : "normal").setFontSize(8);
    const wrapped = cellsText.map((t, i) => pdf.splitTextToSize(l1(t), widths[i] - 2));
    const h = Math.max(...wrapped.map((l) => l.length)) * 3.6 + 2;
    if (y + h > BOTTOM) { pdf.addPage(); y = M; if (!bold) row(["Date", ...COLUMNS.slice(1).map((c) => (c === "Extra cost" ? `Extra cost (${CUR})` : c))], true); }
    let x = M;
    wrapped.forEach((lines, i) => {
      lines.forEach((l, k) => pdf.text(l, x + widths[i] - 1, y + 4 + k * 3.6, { align: "right" }));
      x += widths[i];
    });
    pdf.setDrawColor(200).setLineWidth(0.2).line(M, y + h, M + W, y + h);
    y += h;
  };
  row(COLUMNS.map((c) => (c === "Extra cost" ? `Extra cost (${CUR})` : c)), true);
  for (const r of rows) row(r, false);
  y += 3;
  para(`Daily extra costs add up to the gross ${res.gross.toFixed(2)} ${CUR}. Less the model-check ` +
    `adjustment of ${adj.toFixed(2)} ${CUR}, the extra cost is ${res.net.toFixed(2)} ${CUR}.`, 9);
  return pdf.output("arraybuffer");
}
