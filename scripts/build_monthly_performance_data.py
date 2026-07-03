from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domain.ad_performance import apply_history_metadata, metric, month_range, text


def _load_standalone_payload(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8").strip()
    prefix = "window.MULTIFORCE_STANDALONE_DATA = "
    if raw.startswith(prefix):
        raw = raw[len(prefix) :]
    if raw.endswith(";"):
        raw = raw[:-1]
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError(f"standalone payload must be an object: {path}")
    return payload


def _size_id(value: object) -> str:
    match = re.search(r"\((\d+)\)", text(value))
    return match.group(1) if match else ""


def _empty_group(month: str = "") -> dict[str, Any]:
    return {"month": month, "impressions": 0.0, "clicks": 0.0, "dspAmount": 0.0, "rows": 0}


def _add_row(group: dict[str, Any], row: sqlite3.Row) -> None:
    excluded_impress = float(row["impress_excluding_padding"] or 0.0)
    fallback_impress = float(row["impress"] or 0.0)
    group["impressions"] += excluded_impress if excluded_impress > 0 else fallback_impress
    group["clicks"] += float(row["click"] or 0.0)
    group["dspAmount"] += float(row["advertiser_mu"] or 0.0)
    group["rows"] += 1


def _add_famous_site(site_groups: dict[str, set[str]], size_id: str, row: sqlite3.Row) -> None:
    if text(row["media_quality"]) != "知名媒體":
        return
    site_name = text(row["site_name"])
    if not site_name:
        return
    site_groups.setdefault(size_id, set()).add(site_name)


def _famous_sites_for_size_ids(
    by_size_site: dict[str, set[str]],
    size_ids: list[str],
    *,
    limit: int | None = None,
) -> list[str]:
    sites: set[str] = set()
    for size_id in size_ids:
        sites.update(by_size_site.get(size_id, set()))
    sorted_sites = sorted(sites)
    if limit is None:
        return sorted_sites
    return sorted_sites[:limit]


def _finalize(group: dict[str, Any]) -> dict[str, Any]:
    values = metric(float(group["impressions"]), float(group["clicks"]), float(group["dspAmount"]))
    return {
        "impressions": values["impressions"],
        "clicks": values["clicks"],
        "dspAmount": values["dspAmount"],
        "ctr": values["ctr"],
        "cpm": values["cpm"],
        "cpc": values["cpc"],
        "month": text(group.get("month")),
    }


def _catalog_items(catalog_payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = catalog_payload.get("catalog")
    if not isinstance(items, list):
        raise ValueError("standalone payload missing catalog array")
    return [item for item in items if isinstance(item, dict)]


def build_monthly_performance_payload(
    *,
    monthly_db: Path,
    standalone_js: Path,
    history_start_day: str,
    history_end_day: str,
) -> dict[str, Any]:
    catalog = _catalog_items(_load_standalone_payload(standalone_js))
    months: list[str] = []
    conn = sqlite3.connect(str(monthly_db))
    conn.row_factory = sqlite3.Row
    try:
        columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(monthly_report_rows)").fetchall()
            if row
        }
        site_select = "site_name" if "site_name" in columns else "'' AS site_name"
        media_quality_select = "media_quality" if "media_quality" in columns else "'' AS media_quality"
        rows = conn.execute(
            f"""
            SELECT *, {site_select}, {media_quality_select}
            FROM monthly_report_rows
            WHERE month BETWEEN ? AND ?
              AND creative_size_id != ''
              AND source NOT LIKE '%:pb0_request'
              AND source NOT LIKE '%:pb0_creative_request'
            """,
            (history_start_day[:7], history_end_day[:7]),
        ).fetchall()
        latest_run = conn.execute(
            """
            SELECT run_id
            FROM monthly_report_runs
            WHERE report_kind = 'ssp_regular_monthly_zone_campaign_size'
            ORDER BY end_day DESC, run_id DESC
            LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()

    by_size_month: dict[tuple[str, str], dict[str, Any]] = {}
    by_size_site_latest: dict[str, set[str]] = {}
    for row in rows:
        month = text(row["month"])
        size_id = _size_id(row["creative_size_id"])
        if not month or not size_id:
            continue
        months.append(month)
        group = by_size_month.setdefault((size_id, month), _empty_group(month))
        _add_row(group, row)
        if month == history_end_day[:7]:
            _add_famous_site(by_size_site_latest, size_id, row)

    month_keys = sorted(set(months))
    latest_month = month_keys[-1] if month_keys else history_end_day[:7]

    by_size_id = {
        size_id: {
            **_finalize(group),
            "famousSites": _famous_sites_for_size_ids(by_size_site_latest, [size_id]),
        }
        for (size_id, month), group in by_size_month.items()
        if month == latest_month
    }
    by_month: dict[str, dict[str, dict[str, Any]]] = {}
    for (size_id, month), group in by_size_month.items():
        by_month.setdefault(month, {})[size_id] = _finalize(group)

    by_nid: dict[str, dict[str, Any]] = {}
    for item in catalog:
        nid = text(item.get("nid"))
        title = text(item.get("title"))
        size_ids = [text(size) for size in item.get("sizeIds") or [] if text(size)]
        if not nid or not size_ids:
            continue
        history: list[dict[str, Any]] = []
        for month in month_keys:
            group = _empty_group(month)
            matched_size_ids: list[str] = []
            for size_id in size_ids:
                month_group = by_size_month.get((size_id, month))
                if not month_group:
                    continue
                matched_size_ids.append(size_id)
                group["impressions"] += float(month_group["impressions"])
                group["clicks"] += float(month_group["clicks"])
                group["dspAmount"] += float(month_group["dspAmount"])
                group["rows"] += int(month_group["rows"])
            if not matched_size_ids:
                continue
            row = _finalize(group)
            row.update({"nid": int(nid), "title": title, "sizeIds": size_ids, "matchedSizeIds": matched_size_ids})
            history.append(row)
        if not history or history[-1]["month"] != latest_month:
            continue
        latest = dict(history[-1])
        latest["monthlyHistory"] = history
        latest["famousSites"] = _famous_sites_for_size_ids(by_size_site_latest, size_ids)
        by_nid[nid] = latest

    payload: dict[str, Any] = {
        "source": "monthly_report.sqlite",
        "reportKind": "ssp_regular_api",
        "runId": text(latest_run["run_id"]) if latest_run else "",
        "createdAt": datetime.now().replace(microsecond=0).isoformat(),
        "formula": {
            "impressions": "SUM(impress_excluding_padding if > 0 else impress), source=ssp3_api",
            "ctr": "clicks / impressions * 100",
            "cpm": "advertiser_mu / impressions * 1000",
            "cpc": "advertiser_mu / clicks",
            "history": "latest 3 months; impressions displayed for latest month only",
        },
        "bySizeId": by_size_id,
        "byNid": by_nid,
        "byMonth": by_month,
        "unmappedRows": [],
        "items": [{"month": month} for month in month_keys],
    }
    apply_history_metadata(payload, history_start_day=history_start_day, history_end_day=history_end_day)
    payload.pop("items", None)
    return payload


def write_outputs(payload: dict[str, Any], out_json: Path, standalone_js: Path | None = None) -> None:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if standalone_js is None:
        return
    standalone_payload = _load_standalone_payload(standalone_js)
    standalone_payload["performanceMap"] = payload
    standalone_js.write_text(
        "window.MULTIFORCE_STANDALONE_DATA = "
        + json.dumps(standalone_payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build monthly-performance.json for the ad-format-performance hub.")
    parser.add_argument("--month", required=True, help="Latest month to publish, for example 2026-06.")
    parser.add_argument("--history-months", type=int, default=3)
    parser.add_argument("--monthly-db", default="data/monthly_report.sqlite")
    parser.add_argument("--standalone-js", default="frontend/public/ad-format-performance-hub/multiforce-data/standalone-data.js")
    parser.add_argument("--out-json", default="frontend/public/ad-format-performance-hub/multiforce-data/monthly-performance.json")
    args = parser.parse_args()

    year, month_number = [int(part) for part in args.month.split("-", 1)]
    history_months = max(1, int(args.history_months or 3))
    start_month_number = month_number - history_months + 1
    start_year = year
    while start_month_number <= 0:
        start_year -= 1
        start_month_number += 12
    history_start_day, _ = month_range(f"{start_year:04d}-{start_month_number:02d}")
    _, history_end_day = month_range(args.month)

    payload = build_monthly_performance_payload(
        monthly_db=Path(args.monthly_db),
        standalone_js=Path(args.standalone_js),
        history_start_day=history_start_day,
        history_end_day=history_end_day,
    )
    write_outputs(payload, Path(args.out_json), Path(args.standalone_js))
    print(json.dumps({"status": "ok", "months": payload["months"], "byNid": len(payload["byNid"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
