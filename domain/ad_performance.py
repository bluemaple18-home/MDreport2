from __future__ import annotations

import calendar
from collections import Counter, defaultdict
from typing import Any

DISPLAY_SIZES = {"300x250", "320x480", "300x600", "970x250", "336x280"}

DISPLAY_FORMAT_BY_CONTENT_TYPE = {
    "圖像": "圖像廣告",
    "圖像廣告": "圖像廣告",
    "圖文": "圖文廣告",
    "圖文廣告": "圖文廣告",
    "ZIP": "圖文廣告",
    "直播廣告": "直播廣告",
    "直撥廣告": "直播廣告",
}

AD_FORMAT_HUB_LIVE_TEXT_KEYWORDS = ("直播", "直撥")


def text(value: object) -> str:
    return str(value or "").strip()


def number(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def month_key(value: object) -> str:
    return text(value)[:7]


def month_range(month: str) -> tuple[str, str]:
    year_text, month_text = month.split("-", 1)
    year = int(year_text)
    month_number = int(month_text)
    last_day = calendar.monthrange(year, month_number)[1]
    return f"{year:04d}-{month_number:02d}-01", f"{year:04d}-{month_number:02d}-{last_day:02d}"


def apply_history_metadata(payload: dict[str, Any], *, history_start_day: str, history_end_day: str) -> dict[str, Any]:
    months = sorted({text(item.get("month")) for item in payload.get("items", []) if text(item.get("month"))})
    if not months:
        end_month = month_key(history_end_day)
        months = [end_month] if end_month else []
    latest_month = months[-1] if months else month_key(history_end_day)
    latest_start_day, latest_end_day = month_range(latest_month) if latest_month else (history_start_day, history_end_day)
    payload["startDay"] = latest_start_day
    payload["endDay"] = latest_end_day
    payload["historyStartDay"] = history_start_day
    payload["historyEndDay"] = history_end_day
    payload["months"] = months
    return payload


def display_size(value: object) -> str:
    return text(value).replace(" ", "")


def metric(impressions: float, clicks: float, amount: float) -> dict[str, float]:
    return {
        "impressions": impressions,
        "clicks": clicks,
        "dspAmount": round(amount, 2),
        "ctr": round((clicks / impressions) * 100, 4) if impressions else 0.0,
        "cpm": round((amount / impressions) * 1000, 4) if impressions else 0.0,
        "cpc": round(amount / clicks, 4) if clicks else 0.0,
    }


def display_format_from_content_type(content_type: object) -> str:
    return DISPLAY_FORMAT_BY_CONTENT_TYPE.get(text(content_type), "")


def display_format_from_text_fields(row: dict[str, Any]) -> str:
    """廣告格式成效頁專用：一般廣告若文字欄位帶直播語意，拆到直播廣告。"""
    combined_text = " ".join(
        [
            text(row.get("訂單")),
            text(row.get("素材")),
            text(row.get("廣告形式")),
            text(row.get("尺寸")),
        ]
    ).lower()
    if any(keyword in combined_text for keyword in AD_FORMAT_HUB_LIVE_TEXT_KEYWORDS):
        return "直播廣告"
    if "圖文" in combined_text:
        return "圖文廣告"
    return "圖像廣告"


def empty_group() -> dict[str, Any]:
    return {
        "impressions": 0.0,
        "clicks": 0.0,
        "dspAmount": 0.0,
        "rows": 0,
    }


def add_metric_row(group: dict[str, Any], *, impressions: object, clicks: object, amount: object, creative: object) -> None:
    group["impressions"] += number(impressions)
    group["clicks"] += number(clicks)
    group["dspAmount"] += number(amount)
    group["rows"] += 1


def build_metric_items(groups: dict[tuple[str, ...], dict[str, Any]], fields: tuple[str, ...]) -> list[dict[str, Any]]:
    items = []
    for key, group in groups.items():
        row = dict(zip(fields, key))
        metric_values = metric(group["impressions"], group["clicks"], group["dspAmount"])
        row.update(
            {
                "rows": int(group["rows"]),
                **metric_values,
            }
        )
        items.append({key: value for key, value in row.items() if value != ""})
    return items


def aggregate_display_format_rows(raw_rows: list[dict[str, Any]], *, start_day: str, end_day: str) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], dict[str, Any]] = defaultdict(empty_group)
    content_type_counts: Counter[str] = Counter()

    for row in raw_rows:
        size = display_size(row.get("size_id"))
        if size not in DISPLAY_SIZES:
            continue
        content_type = text(row.get("content_type"))
        content_type_counts[content_type] += 1
        ad_format = display_format_from_content_type(content_type)
        if not ad_format:
            continue
        month = month_key(row.get("data_time"))
        if not month:
            continue

        group = groups[(month, ad_format, size)]
        add_metric_row(
            group,
            impressions=row.get("impress"),
            clicks=row.get("click"),
            amount=row.get("campaign_mu"),
            creative=row.get("creative_id"),
        )

    items = build_metric_items(groups, ("month", "adFormat", "material"))
    items.sort(
        key=lambda item: (
            str(item["month"]),
            str(item["adFormat"]),
            str(item["material"]),
        ),
        reverse=True,
    )
    return {
        "source": "dsp_api_raw",
        "items": items,
        "contentTypeCounts": dict(content_type_counts.most_common()),
    }
