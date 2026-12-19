"""Turn per-statistic hourly `change` series into model rows. No Home Assistant import."""

from __future__ import annotations

from datetime import datetime, timezone

from .model import Row


def _ts(start) -> datetime:
    if isinstance(start, datetime):
        return start.astimezone(timezone.utc)
    return datetime.fromtimestamp(start, timezone.utc)


def _sum(stats: dict, ids: list, by_hour: dict, key: str) -> None:
    """Add each statistic's hourly change into by_hour[hour][key]."""
    for sid in ids:
        for row in stats.get(sid, []):
            if row.get("change") is None:
                continue
            h = _ts(row["start"])
            d = by_hour.setdefault(h, {})
            d[key] = d.get(key, 0.0) + row["change"]


def build_rows(stats: dict, grid_in: list, grid_out: list, solar: list, bat_out: list,
               bat_in: list, cost: list, comp: list, ev: str | None) -> dict:
    """stats: statistic_id -> list of {"start", "change"}; the rest are id lists."""
    by: dict = {}
    for ids, key in ((grid_in, "imp"), (grid_out, "exp"), (solar, "solar"), (bat_out, "bout"),
                     (bat_in, "bin"), (cost, "cost"), (comp, "comp"), ([ev] if ev else [], "ev")):
        _sum(stats, ids, by, key)
    return {
        h: Row(imp=d.get("imp"), exp=d.get("exp", 0.0), solar=d.get("solar", 0.0),
               bout=d.get("bout", 0.0), bin=d.get("bin", 0.0), cost=d.get("cost"),
               comp=d.get("comp"), ev=d.get("ev"))
        for h, d in by.items()
    }
