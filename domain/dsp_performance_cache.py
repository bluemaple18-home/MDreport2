from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


def default_raw_cache_path(start_day: str, end_day: str) -> Path:
    return Path("data/dsp_performance_raw") / f"ad-format-performance-{start_day}_{end_day}.json"


def write_raw_rows_cache(bundle: dict[str, Any], cache_path: Path, *, start_day: str, end_day: str) -> None:
    rows = [row for row in bundle.get("rows", []) if isinstance(row, dict)]
    payload = {
        "source": "dsp_api_raw_cache",
        "startDay": start_day,
        "endDay": end_day,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "recordsTotal": int(bundle.get("records_total") or len(rows)),
        "jobIds": list(bundle.get("job_ids") or []),
        "chunkMode": str(bundle.get("chunk_mode") or ""),
        "chunkDays": int(bundle.get("chunk_days") or 0),
        "rows": rows,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_raw_rows_cache(cache_path: Path) -> dict[str, Any]:
    payload = json.loads(cache_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"raw cache must be a JSON object: {cache_path}")
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError(f"raw cache missing rows array: {cache_path}")
    payload["rows"] = [row for row in rows if isinstance(row, dict)]
    return payload


def resolve_raw_rows_bundle(
    *,
    start_day: str,
    end_day: str,
    source_raw_json: str | None = None,
    raw_cache_json: str | None = None,
    refresh_api: bool = False,
    fetch_bundle: Callable[[], dict[str, Any]],
) -> tuple[dict[str, Any], Path, str]:
    cache_path = Path(raw_cache_json) if raw_cache_json else default_raw_cache_path(start_day, end_day)
    if source_raw_json:
        source_path = Path(source_raw_json)
        return load_raw_rows_cache(source_path), source_path, "source_raw_json"
    if cache_path.exists() and not refresh_api:
        return load_raw_rows_cache(cache_path), cache_path, "cache"

    bundle = fetch_bundle()
    write_raw_rows_cache(bundle, cache_path, start_day=start_day, end_day=end_day)
    return bundle, cache_path, "api"
