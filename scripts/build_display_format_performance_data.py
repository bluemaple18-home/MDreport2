from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domain.ad_performance import aggregate_display_format_rows, apply_history_metadata
from domain.dsp_performance_cache import resolve_raw_rows_bundle
from infra.dsp_api import DspApiClient, resolve_dsp_api_settings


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
    parser = argparse.ArgumentParser(description="Build display ad format-size performance data from DSP raw report rows.")
    parser.add_argument("--start-day", required=True)
    parser.add_argument("--end-day", required=True)
    parser.add_argument(
        "--out-json",
        default="frontend/public/ad-format-performance-hub/multiforce-data/display-format-performance.json",
    )
    parser.add_argument(
        "--out-js",
        default="frontend/public/ad-format-performance-hub/multiforce-data/display-format-performance.js",
    )
    parser.add_argument("--source-raw-json", default=None, help="Rebuild from a specific saved DSP raw rows cache.")
    parser.add_argument("--raw-cache-json", default=None, help="Override the default cache path.")
    parser.add_argument("--refresh-api", action="store_true", help="Ignore the default cache and fetch DSP API again.")
    args = parser.parse_args()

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

    payload = aggregate_display_format_rows(raw_rows, start_day=args.start_day, end_day=args.end_day)
    payload["recordsTotal"] = int(bundle.get("recordsTotal") or bundle.get("records_total") or len(raw_rows))
    payload["jobIds"] = list(bundle.get("jobIds") or bundle.get("job_ids") or [])
    apply_history_metadata(payload, history_start_day=args.start_day, history_end_day=args.end_day)
    write_outputs(payload, Path(args.out_json), Path(args.out_js))
    print(json.dumps({"items": len(payload["items"]), "recordsTotal": payload["recordsTotal"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
