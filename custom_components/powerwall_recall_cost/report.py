"""The claim report: a PDF and a CSV. No Home Assistant import."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

from .const import VERSION

COLUMNS = ["Date", "Actual import kWh", "Healthy import kWh", "Actual export kWh",
           "Healthy export kWh", "Extra cost", "EV share"]


def l1(text) -> str:
    """Core PDF fonts are latin-1 only: swap the common typographic characters, drop the rest."""
    for a, b in {"\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"',
                 "\u201d": '"', "\u2026": "...", "\u2192": ">", "\u00a0": " "}.items():
        text = str(text).replace(a, b)
    return text.encode("latin-1", "replace").decode("latin-1")


def table_rows(res) -> list[list[str]]:
    return [[d.date.isoformat(), f"{d.imp:.2f}", f"{d.m_imp:.2f}", f"{d.exp:.2f}", f"{d.m_exp:.2f}",
             f"{d.extra_cost:.2f}", f"{d.ev_cost:.2f}"] for d in res.days]


def write_csv(path: Path, res) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(table_rows(res))


def _para(pdf: FPDF, text: str, size: int = 10, style: str = "") -> None:
    pdf.set_font("Helvetica", style, size)
    pdf.multi_cell(0, 5, l1(text), new_x="LMARGIN", new_y="NEXT")


def _head(pdf: FPDF, text: str) -> None:
    pdf.ln(3)
    _para(pdf, text, 12, "B")


def write_pdf(path: Path, res, meta: dict) -> None:
    """meta: see the button for the keys; dates are aware datetimes in local time."""
    cur = meta["currency"]
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    _para(pdf, "Powerwall recall: extra electricity cost", 18, "B")
    pdf.ln(2)
    claim = [("Name", meta.get("owner_name")), ("Site address", meta.get("site_address")),
             ("Recalled serial number(s)", meta.get("serials")), ("Tesla reference", meta.get("tesla_ref"))]
    if any(v for _, v in claim):
        _head(pdf, "Claim details")
        for k, v in claim:
            if v:
                _para(pdf, f"{k}: {v}")

    _head(pdf, "Site summary")
    out = f"{meta['fault_start']:%d %B %Y, %H:%M}"
    back = (f"replaced on {meta['replaced_on']:%d %B %Y}" if meta.get("replaced_on")
            else f"still out as of {meta['today']:%d %B %Y}")
    for line in (f"Powerwall 2 units at the site: {meta['units_total']}",
                 f"Units recalled: {meta['units_recalled']}",
                 f"Out of service from: {out}", f"Replaced: {back}",
                 f"Backup reserve: {meta['reserve']:g}%", f"Currency: {cur}"):
        _para(pdf, line)

    _head(pdf, "Headline figures")
    _para(pdf, f"Extra electricity cost: {res.net:.2f} {cur}", 11, "B")
    _para(pdf, f"Extra energy taken from the grid: {res.extra_kwh:.1f} kWh")
    if res.ev_cost is not None:
        _para(pdf, f"Of which from charging the EV: {res.ev_cost:.2f} {cur} (before the model-check adjustment)")
    _para(pdf, f"Days counted: {res.counted_days:.1f}")
    if res.skipped_hours:
        _para(pdf, f"Hours with missing data, not counted: {res.skipped_hours}")

    _head(pdf, "How this was worked out")
    _para(pdf, (
        "Every hour, the house's real solar and electricity use were run through a model of the same site "
        "with all its Powerwall 2 batteries working. The model charges from spare solar, covers the house "
        "in the evening, and keeps the backup reserve. The extra cost is what the site really paid the grid "
        "minus what the model says it would have paid, priced at the rates recorded in Home Assistant's "
        "Energy dashboard. A model of a whole site is never perfect, so it was first run on the 14 days "
        "before the fault, when the batteries were healthy, and its average daily error was taken off the "
        "total."))

    _head(pdf, "Model check")
    if res.calibrated:
        _para(pdf, (
            f"Over the {res.calibration_days:.0f} days before the fault the model's grid cost was "
            f"{res.calibration_model_cost:.2f} {cur} and the real cost was {res.calibration_actual_cost:.2f} {cur}. "
            f"The difference, {res.bias_per_day:.2f} {cur} per day, was subtracted from the total "
            f"(gross {res.gross:.2f} {cur}, adjustment {res.bias_per_day * res.counted_hours / 24:.2f} {cur})."))
    else:
        _para(pdf, ("There was not enough data before the fault (fewer than 3 days) to check the model, so "
                    "no adjustment was made. The estimate is less certain."))

    _head(pdf, "Assumptions")
    for line in (f"Each Powerwall 2: {meta['kwh_per_unit']:g} kWh and {meta['kw_per_unit']:g} kW.",
                 "94% efficiency each way, with charging slowing above 82% full.",
                 "Prices are those set in the Home Assistant Energy dashboard.",
                 ("The model charges from the grid in hours where power costs "
                  f"{meta['grid_charge_below']:g} {cur}/kWh or less."),
                 "Energy data is hourly, from Home Assistant's long-term statistics."):
        _para(pdf, "- " + line)

    pdf.ln(4)
    _para(pdf, (f"An estimate made by Powerwall Recall Cost {VERSION}, {meta['today']:%d %B %Y}. "
                "Not affiliated with or endorsed by Tesla."), 8, "I")

    pdf.add_page()
    _para(pdf, "Day by day", 14, "B")
    pdf.ln(2)
    pdf.set_font("Helvetica", "", 8)
    rows = table_rows(res)
    tot = lambda f: f"{sum(f(d) for d in res.days):.2f}"  # noqa: E731
    rows.append(["Total", tot(lambda d: d.imp), tot(lambda d: d.m_imp), tot(lambda d: d.exp),
                 tot(lambda d: d.m_exp), tot(lambda d: d.extra_cost), tot(lambda d: d.ev_cost)])
    with pdf.table(col_widths=(22, 16, 16, 16, 16, 14, 14), text_align="RIGHT") as table:
        head = table.row()
        for c in COLUMNS:
            head.cell(c if c != "Extra cost" else f"Extra cost ({cur})")
        for r in rows:
            row = table.row()
            for v in r:
                row.cell(v)
    pdf.ln(3)
    _para(pdf, (f"Daily extra costs add up to the gross {res.gross:.2f} {cur}. Less the model-check "
                f"adjustment of {res.bias_per_day * res.counted_hours / 24:.2f} {cur}, the extra cost is {res.net:.2f} {cur}."), 9)
    pdf.output(str(path))


def write_report(folder: Path, slug: str, res, meta: dict) -> tuple[str, str]:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{slug}-{meta['today']:%Y-%m-%d}"
    write_pdf(folder / f"{stem}.pdf", res, meta)
    write_csv(folder / f"{stem}.csv", res)
    return f"{stem}.pdf", f"{stem}.csv"
