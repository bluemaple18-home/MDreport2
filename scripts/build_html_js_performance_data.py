from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domain.ad_performance import (
    DISPLAY_SIZES,
    add_metric_row,
    apply_history_metadata,
    build_metric_items,
    display_format_from_text_fields,
    empty_group,
    month_key,
    text,
)
from domain.dsp_performance_cache import resolve_raw_rows_bundle
from infra.dsp_api import DspApiClient, normalize_dsp_report_rows, resolve_dsp_api_settings


def aggregate_html_js_rows(
    raw_rows: list[dict[str, Any]],
    *,
    start_day: str,
    end_day: str,
    include_keys: set[tuple[str, str, str, str, str]] | None = None,
) -> dict[str, Any]:
    normalized_rows = normalize_dsp_report_rows(raw_rows)
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = defaultdict(empty_group)

    for raw_row, normalized_row in zip(raw_rows, normalized_rows):
        if text(normalized_row.get("素材樣板")).upper() != "HTML/JS":
            continue
        if include_keys is not None and _row_key(
            text(normalized_row.get("日期時間"))[:10],
            normalized_row.get("經銷商"),
            normalized_row.get("訂單"),
            normalized_row.get("素材"),
            normalized_row.get("尺寸"),
        ) not in include_keys:
            continue
        month = month_key(normalized_row.get("日期時間"))
        if not month:
            continue
        final_format = text(normalized_row.get("最終廣告形式")) or text(normalized_row.get("廣告形式"))
        material = text(normalized_row.get("尺寸")) or text(normalized_row.get("廣告形式"))
        display_format = ""
        if final_format == "一般廣告" and material not in DISPLAY_SIZES:
            continue
        if final_format == "一般廣告":
            display_format = display_format_from_text_fields(normalized_row)

        key = (month, final_format, material, display_format)
        group = groups[key]
        add_metric_row(
            group,
            impressions=raw_row.get("impress"),
            clicks=raw_row.get("click"),
            amount=raw_row.get("campaign_mu"),
            creative=normalized_row.get("素材"),
        )

    items = build_metric_items(groups, ("month", "adFormat", "material", "displayFormat"))

    items.sort(
        key=lambda item: (
            str(item["month"]),
            float(item["impressions"]),
            float(item["dspAmount"]),
        ),
        reverse=True,
    )
    return {
        "source": "dsp_api_raw",
        "filterSource": "order_daily_rawdata_keys" if include_keys is not None else "",
        "materialTemplate": "HTML/JS",
        "items": items,
    }


def _id_prefix(value: object) -> str:
    value_text = text(value)
    if ")" in value_text and value_text.startswith("("):
        return value_text.split(")", 1)[0] + ")"
    return value_text


def _row_key(date: object, distributor: object, order: object, creative: object, size: object) -> tuple[str, str, str, str, str]:
    return (
        text(date)[:10],
        text(distributor),
        _id_prefix(order),
        _id_prefix(creative),
        text(size),
    )


def load_csv_html_js_keys(csv_path: Path) -> set[tuple[str, str, str, str, str]]:
    keys: set[tuple[str, str, str, str, str]] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if text(row.get("素材樣板")).upper() != "HTML/JS":
                continue
            keys.add(_row_key(row.get("日期時間"), row.get("經銷商"), row.get("訂單"), row.get("素材"), row.get("尺寸")))
    return keys


def aggregate_html_js_csv_rows(csv_path: Path, *, start_day: str, end_day: str) -> dict[str, Any]:
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = defaultdict(empty_group)

    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if text(row.get("素材樣板")).upper() != "HTML/JS":
                continue
            month = month_key(row.get("日期時間"))
            material = text(row.get("尺寸"))
            if not month or not material:
                continue
            ad_format = "一般廣告" if material in DISPLAY_SIZES else "創意廣告"
            display_format = ""
            if ad_format == "一般廣告" and material not in DISPLAY_SIZES:
                continue
            if ad_format == "一般廣告":
                display_format = display_format_from_text_fields(
                    {
                        "訂單": row.get("訂單"),
                        "素材": row.get("素材"),
                        "廣告形式": row.get("廣告形式"),
                        "尺寸": row.get("尺寸"),
                    }
                )

            key = (month, ad_format, material, display_format)
            group = groups[key]
            add_metric_row(
                group,
                impressions=str(row.get("曝光數") or "").replace(",", ""),
                clicks=str(row.get("點擊數") or "").replace(",", ""),
                amount=str(row.get("執行金額") or "").replace(",", ""),
                creative=row.get("素材"),
            )

    items = build_metric_items(groups, ("month", "adFormat", "material", "displayFormat"))

    items.sort(
        key=lambda item: (
            str(item["month"]),
            float(item["impressions"]),
            float(item["dspAmount"]),
        ),
        reverse=True,
    )
    return {
        "source": "order_daily_csv",
        "sourceFile": str(csv_path),
        "materialTemplate": "HTML/JS",
        "items": items,
    }


def write_outputs(payload: dict[str, Any], out_json: Path, out_js: Path) -> None:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    pretty = json.dumps(payload, ensure_ascii=False, indent=2)
    out_json.write_text(pretty + "\n", encoding="utf-8")
    out_js.write_text(
        "window.MULTIFORCE_HTML_JS_PERFORMANCE = "
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build HTML/JS ad performance data from DSP raw report rows.")
    parser.add_argument("--start-day", required=True)
    parser.add_argument("--end-day", required=True)
    parser.add_argument("--source-csv", default=None)
    parser.add_argument("--source-raw-json", default=None, help="Rebuild from a specific saved DSP raw rows cache.")
    parser.add_argument("--filter-keys-csv", default=None)
    parser.add_argument("--raw-cache-json", default=None, help="Override the default cache path.")
    parser.add_argument("--refresh-api", action="store_true", help="Ignore the default cache and fetch DSP API again.")
    parser.add_argument(
        "--out-json",
        default="frontend/public/ad-format-performance-hub/multiforce-data/html-js-performance.json",
    )
    parser.add_argument(
        "--out-js",
        default="frontend/public/ad-format-performance-hub/multiforce-data/html-js-performance.js",
    )
    args = parser.parse_args()

    if args.source_csv:
        payload = aggregate_html_js_csv_rows(Path(args.source_csv), start_day=args.start_day, end_day=args.end_day)
        payload["recordsTotal"] = int(sum(int(item["rows"]) for item in payload["items"]))
    else:
        bundle, _raw_cache_path, _raw_source = resolve_raw_rows_bundle(
            start_day=args.start_day,
            end_day=args.end_day,
            source_raw_json=args.source_raw_json,
            raw_cache_json=args.raw_cache_json,
            refresh_api=bool(args.refresh_api),
            fetch_bundle=lambda: DspApiClient(resolve_dsp_api_settings()).fetch_report_bundle(
                start_day=args.start_day,
                end_day=args.end_day,
            ),
        )
        raw_rows = [row for row in bundle.get("rows", []) if isinstance(row, dict)]
        payload = aggregate_html_js_rows(
            raw_rows,
            start_day=args.start_day,
            end_day=args.end_day,
            include_keys=load_csv_html_js_keys(Path(args.filter_keys_csv)) if args.filter_keys_csv else None,
        )
        payload["recordsTotal"] = int(bundle.get("recordsTotal") or bundle.get("records_total") or len(raw_rows))
    payload["htmlJsRows"] = sum(int(item["rows"]) for item in payload["items"])
    apply_history_metadata(payload, history_start_day=args.start_day, history_end_day=args.end_day)
    write_outputs(payload, Path(args.out_json), Path(args.out_js))
    print(json.dumps({"status": "ok", "items": len(payload["items"]), "htmlJsRows": payload["htmlJsRows"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
