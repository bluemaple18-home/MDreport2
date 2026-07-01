from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domain.ad_performance import (
    add_metric_row,
    apply_history_metadata,
    build_metric_items,
    display_format_from_text_fields,
    month_range,
    text,
)

DISPLAY_SIZE_BY_ID = {
    "1": "300x250",
    "7": "320x480",
    "15": "300x600",
    "20": "970x250",
    "42": "336x280",
}

DISPLAY_FORMATS = {"圖像廣告", "圖文廣告", "直播廣告", "直撥廣告"}


def _size_id(value: object) -> str:
    match = re.search(r"\((\d+)\)", text(value))
    return match.group(1) if match else ""


def _display_format(row: sqlite3.Row) -> str:
    value = row["ad_format"]
    ad_format = text(value)
    if ad_format == "直撥廣告":
        return "直播廣告"
    if ad_format == "一般廣告":
        return display_format_from_text_fields(
            {
                "訂單": row["campaign_name"],
                "素材": row["creative_size_id"],
                "廣告形式": row["ad_format"],
                "尺寸": row["creative_size_id"],
            }
        )
    return ad_format if ad_format in DISPLAY_FORMATS else ""


def build_display_payload(*, monthly_db: Path, history_start_day: str, history_end_day: str) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], dict[str, Any]] = defaultdict(lambda: {"impressions": 0.0, "clicks": 0.0, "dspAmount": 0.0, "rows": 0})
    content_type_counts: Counter[str] = Counter()
    conn = sqlite3.connect(str(monthly_db))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT month, campaign_name, creative_size_id, ad_format, source, impress, impress_excluding_padding, click, advertiser_mu
            FROM monthly_report_rows
            WHERE month BETWEEN ? AND ?
              AND creative_size_id != ''
              AND source NOT LIKE '%:pb0_request'
              AND source NOT LIKE '%:pb0_creative_request'
            """,
            (history_start_day[:7], history_end_day[:7]),
        ).fetchall()
    finally:
        conn.close()

    for row in rows:
        size = DISPLAY_SIZE_BY_ID.get(_size_id(row["creative_size_id"]))
        ad_format = _display_format(row)
        if not size or not ad_format:
            continue
        content_type_counts[ad_format] += 1
        impressions = float(row["impress_excluding_padding"] or 0.0) or float(row["impress"] or 0.0)
        add_metric_row(
            groups[(text(row["month"]), ad_format, size)],
            impressions=impressions,
            clicks=row["click"],
            amount=row["advertiser_mu"],
            creative=row["creative_size_id"],
        )

    payload: dict[str, Any] = {
        "source": "monthly_report.sqlite",
        "items": build_metric_items(groups, ("month", "adFormat", "material")),
        "contentTypeCounts": dict(content_type_counts.most_common()),
        "recordsTotal": len(rows),
        "jobIds": [],
    }
    payload["items"].sort(
        key=lambda item: (str(item["month"]), str(item["adFormat"]), str(item["material"])),
        reverse=True,
    )
    apply_history_metadata(payload, history_start_day=history_start_day, history_end_day=history_end_day)
    return payload


def write_outputs(payload: dict[str, Any], out_json: Path, out_js: Path) -> None:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_js.write_text(
        "window.MULTIFORCE_DISPLAY_FORMAT_PERFORMANCE = "
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build display format-size performance data from monthly_report.sqlite.")
    parser.add_argument("--month", required=True)
    parser.add_argument("--history-months", type=int, default=3)
    parser.add_argument("--monthly-db", default="data/monthly_report.sqlite")
    parser.add_argument("--out-json", default="frontend/public/ad-format-performance-hub/multiforce-data/display-format-performance.json")
    parser.add_argument("--out-js", default="frontend/public/ad-format-performance-hub/multiforce-data/display-format-performance.js")
    args = parser.parse_args()

    year, month_number = [int(part) for part in args.month.split("-", 1)]
    start_month_number = month_number - max(1, int(args.history_months or 3)) + 1
    start_year = year
    while start_month_number <= 0:
        start_year -= 1
        start_month_number += 12
    history_start_day, _ = month_range(f"{start_year:04d}-{start_month_number:02d}")
    _, history_end_day = month_range(args.month)
    payload = build_display_payload(
        monthly_db=Path(args.monthly_db),
        history_start_day=history_start_day,
        history_end_day=history_end_day,
    )
    write_outputs(payload, Path(args.out_json), Path(args.out_js))
    print(json.dumps({"status": "ok", "months": payload["months"], "items": len(payload["items"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
