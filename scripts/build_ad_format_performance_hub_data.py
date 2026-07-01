from __future__ import annotations

import argparse
import calendar
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domain.ad_performance import aggregate_display_format_rows
from domain.dsp_performance_cache import resolve_raw_rows_bundle
from infra.dsp_api import DspApiClient, resolve_dsp_api_settings
from scripts.build_display_format_performance_data import write_outputs as write_display_outputs
from scripts.build_html_js_performance_data import aggregate_html_js_rows, load_csv_html_js_keys, write_outputs as write_html_outputs


def resolve_month_range(month: str) -> tuple[str, str]:
    year_text, month_text = month.split("-", 1)
    year = int(year_text)
    month_number = int(month_text)
    last_day = calendar.monthrange(year, month_number)[1]
    return f"{year:04d}-{month_number:02d}-01", f"{year:04d}-{month_number:02d}-{last_day:02d}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build all ad-format-performance-hub DSP performance files from one raw source.")
    parser.add_argument("--month", default=None, help="Month to build, for example 2026-05. Expands to the full calendar month.")
    parser.add_argument("--start-day", default=None)
    parser.add_argument("--end-day", default=None)
    parser.add_argument("--source-raw-json", default=None, help="Rebuild from a specific saved DSP raw rows cache.")
    parser.add_argument("--raw-cache-json", default=None, help="Override the default cache path.")
    parser.add_argument("--refresh-api", action="store_true", help="Ignore the default cache and fetch DSP API again.")
    parser.add_argument("--filter-keys-csv", default=None)
    parser.add_argument(
        "--display-out-json",
        default="frontend/public/ad-format-performance-hub/multiforce-data/display-format-performance.json",
    )
    parser.add_argument(
        "--display-out-js",
        default="frontend/public/ad-format-performance-hub/multiforce-data/display-format-performance.js",
    )
    parser.add_argument(
        "--html-out-json",
        default="frontend/public/ad-format-performance-hub/multiforce-data/html-js-performance.json",
    )
    parser.add_argument(
        "--html-out-js",
        default="frontend/public/ad-format-performance-hub/multiforce-data/html-js-performance.js",
    )
    args = parser.parse_args()
    if args.month:
        start_day, end_day = resolve_month_range(args.month)
    elif args.start_day and args.end_day:
        start_day, end_day = args.start_day, args.end_day
    else:
        parser.error("Provide either --month or both --start-day and --end-day.")

    bundle, raw_cache_path, raw_source = resolve_raw_rows_bundle(
        start_day=start_day,
        end_day=end_day,
        source_raw_json=args.source_raw_json,
        raw_cache_json=args.raw_cache_json,
        refresh_api=bool(args.refresh_api),
        fetch_bundle=lambda: DspApiClient(resolve_dsp_api_settings()).fetch_report_bundle(
            start_day=start_day,
            end_day=end_day,
        ),
    )
    raw_rows = [row for row in bundle.get("rows", []) if isinstance(row, dict)]

    records_total = int(bundle.get("recordsTotal") or bundle.get("records_total") or len(raw_rows))
    job_ids = list(bundle.get("jobIds") or bundle.get("job_ids") or [])

    display_payload = aggregate_display_format_rows(raw_rows, start_day=start_day, end_day=end_day)
    display_payload["recordsTotal"] = records_total
    display_payload["jobIds"] = job_ids
    write_display_outputs(display_payload, Path(args.display_out_json), Path(args.display_out_js))

    html_payload = aggregate_html_js_rows(
        raw_rows,
        start_day=start_day,
        end_day=end_day,
        include_keys=load_csv_html_js_keys(Path(args.filter_keys_csv)) if args.filter_keys_csv else None,
    )
    html_payload["recordsTotal"] = records_total
    html_payload["htmlJsRows"] = sum(int(item["rows"]) for item in html_payload["items"])
    write_html_outputs(html_payload, Path(args.html_out_json), Path(args.html_out_js))

    print(
        json.dumps(
            {
                "status": "ok",
                "rawSource": raw_source,
                "rawCache": str(raw_cache_path),
                "recordsTotal": records_total,
                "displayItems": len(display_payload["items"]),
                "htmlJsItems": len(html_payload["items"]),
                "htmlJsRows": html_payload["htmlJsRows"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
