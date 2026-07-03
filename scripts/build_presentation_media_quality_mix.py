from __future__ import annotations

import csv
import html
import json
import calendar
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MONTHLY_DB = ROOT / "data" / "monthly_report.sqlite"
OUTPUT_DIR = ROOT / "artifacts" / "presentation_media_quality_mix_202602_202604"
PACK_INDEX = ROOT / "artifacts" / "MDREP-FRONTEND-009_materials_pack.md"
EXCLUDED_GENERAL_GROUP_ID = 117


def _fmt(value: int) -> str:
    return f"{value:,}"


def _load_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    conn = sqlite3.connect(str(MONTHLY_DB))
    try:
        months = _available_months(conn)
        excluded_group = conn.execute(
            """
            SELECT group_name, COUNT(*)
            FROM monthly_zone_groups
            WHERE group_id = ?
            GROUP BY group_name
            """,
            (EXCLUDED_GENERAL_GROUP_ID,),
        ).fetchone()
        excluded_group_name = str(excluded_group[0] if excluded_group else "")
        excluded_zone_count = int(excluded_group[1] if excluded_group else 0)
        for month, label in months:
            req_known = _sum_metric(
                conn,
                month=month,
                source="ssp3_api:pb0_request",
                field="request_including_padding",
                media_quality="知名媒體",
                exclude_group_id=None,
            )
            req_general_raw = _sum_metric(
                conn,
                month=month,
                source="ssp3_api:pb0_request",
                field="request_including_padding",
                media_quality="一般媒體",
                exclude_group_id=None,
            )
            req_general = _sum_metric(
                conn,
                month=month,
                source="ssp3_api:pb0_request",
                field="request_including_padding",
                media_quality="一般媒體",
                exclude_group_id=EXCLUDED_GENERAL_GROUP_ID,
            )
            imp_known = _sum_metric(
                conn,
                month=month,
                source="ssp3_api",
                field="impress_excluding_padding",
                media_quality="知名媒體",
                exclude_group_id=None,
            )
            imp_general_raw = _sum_metric(
                conn,
                month=month,
                source="ssp3_api",
                field="impress_excluding_padding",
                media_quality="一般媒體",
                exclude_group_id=None,
            )
            imp_general = _sum_metric(
                conn,
                month=month,
                source="ssp3_api",
                field="impress_excluding_padding",
                media_quality="一般媒體",
                exclude_group_id=EXCLUDED_GENERAL_GROUP_ID,
            )
            for metric, metric_label, general, general_raw, known, source, field in [
                (
                    "request",
                    "請求數",
                    req_general,
                    req_general_raw,
                    req_known,
                    "ssp3_api:pb0_request",
                    "request_including_padding",
                ),
                (
                    "impression",
                    "曝光數",
                    imp_general,
                    imp_general_raw,
                    imp_known,
                    "ssp3_api",
                    "impress_excluding_padding",
                ),
            ]:
                denom = general + known
                rows.append(
                    {
                        "month": month,
                        "month_label": label,
                        "metric": metric,
                        "metric_label": metric_label,
                        "general_media": general,
                        "general_media_raw": general_raw,
                        "general_excluded_group_id": EXCLUDED_GENERAL_GROUP_ID,
                        "general_excluded_group_name": excluded_group_name,
                        "general_excluded_zone_count": excluded_zone_count,
                        "general_excluded_amount": general_raw - general,
                        "general_share_pct": round(general / denom * 100) if denom else 0,
                        "known_media": known,
                        "known_share_pct": round(known / denom * 100) if denom else 0,
                        "source": source,
                        "field": field,
                    }
                )
    finally:
        conn.close()
    return rows


def _available_months(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    rows = conn.execute(
        """
        SELECT month
        FROM monthly_report_rows
        WHERE source IN ('ssp3_api', 'ssp3_api:pb0_request')
          AND media_quality IN ('一般媒體', '知名媒體')
        GROUP BY month
        HAVING SUM(CASE WHEN source = 'ssp3_api' THEN 1 ELSE 0 END) > 0
           AND SUM(CASE WHEN source = 'ssp3_api:pb0_request' THEN 1 ELSE 0 END) > 0
        ORDER BY month DESC
        """
    ).fetchall()
    return [(str(row[0]), _month_label(str(row[0]))) for row in rows if str(row[0] or "").strip()]


def _month_label(month: str) -> str:
    try:
        month_index = int(month.split("-")[1])
    except (IndexError, ValueError):
        return month
    if 1 <= month_index <= 12:
        return calendar.month_abbr[month_index]
    return month


def _sum_metric(
    conn: sqlite3.Connection,
    *,
    month: str,
    source: str,
    field: str,
    media_quality: str,
    exclude_group_id: int | None,
) -> int:
    exclude_clause = ""
    params: list[object] = [field, month, source, media_quality]
    if exclude_group_id is not None:
        exclude_clause = """
          AND zone_id NOT IN (
            SELECT zone_id
            FROM monthly_zone_groups
            WHERE group_id = ?
          )
        """
        params.append(exclude_group_id)
    row = conn.execute(
        f"""
        SELECT ROUND(SUM(CASE ? WHEN 'request_including_padding' THEN request_including_padding
                                WHEN 'impress_excluding_padding' THEN impress_excluding_padding
                                ELSE 0 END))
        FROM monthly_report_rows
        WHERE month = ?
          AND source = ?
          AND media_quality = ?
        {exclude_clause}
        """,
        params,
    ).fetchone()
    return int(row[0] or 0)


def _write_csv(rows: list[dict[str, object]]) -> Path:
    path = OUTPUT_DIR / "media_quality_mix_2026_02_04.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _write_json(rows: list[dict[str, object]]) -> Path:
    path = OUTPUT_DIR / "media_quality_mix_2026_02_04.json"
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _write_markdown(rows: list[dict[str, object]]) -> Path:
    path = OUTPUT_DIR / "media_quality_mix_2026_02_04.md"
    months = sorted({str(row["month"]) for row in rows})
    month_range = f"{months[0]} 至 {months[-1]}" if months else "無"
    lines = [
        "# 媒體類別請求與曝光占比素材",
        "",
        "## 口徑",
        "",
        f"- 月份：{month_range}（輸出 DB 中同時具備請求與曝光來源的全部月份）。",
        "- 請求數：包含店檔，取 `monthly_report_rows.source = ssp3_api:pb0_request` 的 `request_including_padding`。",
        "- 曝光數：不包含店檔，取 `monthly_report_rows.source = ssp3_api` 的 `impress_excluding_padding`。",
        "- 一般媒體：已排除 `monthly_zone_groups.group_id = 117`（子聯播網）創造的流量。",
        "- 知名媒體：不排除 group 117。",
        "- 占比：只在 `一般媒體` 與 `知名媒體` 兩類之間計算。",
        "- 2026-02 至 2026-03 已先用 `backfill-monthly-media-quality` 回填 `media_quality`；該命令只更新 site/media_quality，不改指標值。",
        "",
        "## 表格",
        "",
        "| 月份 | 指標 | 一般媒體 | 占比 | 知名媒體 | 占比 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            "| {month} | {metric} | {general} | {general_pct}% | {known} | {known_pct}% |".format(
                month=row["month_label"],
                metric=row["metric_label"],
                general=_fmt(int(row["general_media"])),
                general_pct=row["general_share_pct"],
                known=_fmt(int(row["known_media"])),
                known_pct=row["known_share_pct"],
            )
        )
    lines.extend(
        [
            "",
            "## 檔案",
            "",
            "- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.svg`",
            "- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.png`",
            "- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.csv`",
            "- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.json`",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _write_svg(rows: list[dict[str, object]]) -> Path:
    path = OUTPUT_DIR / "media_quality_mix_2026_02_04.svg"
    width = 1800
    x0, y0 = 80, 88
    col_widths = [170, 320, 320, 290, 300, 260]
    row_heights = [64] + [58] * len(rows)
    height = y0 + sum(row_heights) + 180
    xs = [x0]
    for col_width in col_widths:
        xs.append(xs[-1] + col_width)
    ys = [y0]
    for row_height in row_heights:
        ys.append(ys[-1] + row_height)

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        "<style>text{font-family:STHeiti,'PingFang TC','Noto Sans CJK TC',Arial,sans-serif;} .head{font-size:30px;font-weight:700;} .cell{font-size:30px;} .month{font-size:32px;font-weight:700;} .metric{font-size:29px;font-weight:700;} .note{font-size:22px;fill:#444;}</style>",
        '<text x="80" y="44" class="head">媒體類別請求與曝光占比（一般媒體扣除子聯播網）</text>',
        '<text x="80" y="72" class="note">請求含店檔；曝光不含店檔；一般媒體排除 monthly_zone_groups.group_id=117</text>',
    ]

    headers = ["", "", "一般媒體", "占比", "知名媒體", "占比"]
    for index, text in enumerate(headers):
        fill = "#ffffff" if index < 2 else ("#d9d9d9" if index < 4 else "#ffc000")
        svg.append(
            f'<rect x="{xs[index]}" y="{ys[0]}" width="{col_widths[index]}" height="{row_heights[0]}" fill="{fill}" stroke="#111" stroke-width="2"/>'
        )
        if text:
            svg.append(
                f'<text x="{xs[index] + col_widths[index] / 2}" y="{ys[0] + 42}" text-anchor="middle" class="head">{html.escape(text)}</text>'
            )
    svg.append(
        f'<rect x="{xs[0]}" y="{ys[0]}" width="{col_widths[0] + col_widths[1]}" height="{row_heights[0]}" fill="none" stroke="#111" stroke-width="2"/>'
    )
    svg.append(
        f'<text x="{xs[0] + (col_widths[0] + col_widths[1]) / 2}" y="{ys[0] + 42}" text-anchor="middle" class="head">媒體類別</text>'
    )

    for index, row in enumerate(rows):
        y = ys[index + 1]
        is_impression = row["metric"] == "impression"
        fills = [
            "#ffffff",
            "#f8e0cf" if is_impression else "#ffffff",
            "#f2f2f2" if is_impression else "#ffffff",
            "#f2f2f2" if is_impression else "#ffffff",
            "#f8e0cf" if is_impression else "#ffffff",
            "#f8e7c8" if is_impression else "#ffffff",
        ]
        values = [
            "",
            str(row["metric_label"]),
            _fmt(int(row["general_media"])),
            f"{row['general_share_pct']}%",
            _fmt(int(row["known_media"])),
            f"{row['known_share_pct']}%",
        ]
        for col_index, value in enumerate(values):
            if col_index == 0:
                continue
            svg.append(
                f'<rect x="{xs[col_index]}" y="{y}" width="{col_widths[col_index]}" height="{row_heights[index + 1]}" fill="{fills[col_index]}" stroke="#111" stroke-width="2"/>'
            )
            if value:
                cls = "metric" if col_index == 1 else "cell"
                color = "#d60000" if is_impression and col_index == 5 else "#111"
                svg.append(
                    f'<text x="{xs[col_index] + col_widths[col_index] / 2}" y="{y + 39}" text-anchor="middle" class="{cls}" fill="{color}">{html.escape(value)}</text>'
                )
        if is_impression:
            cx = xs[5] + col_widths[5] / 2
            cy = y + row_heights[index + 1] / 2
            svg.append(f'<ellipse cx="{cx}" cy="{cy}" rx="50" ry="34" fill="none" stroke="#ff0000" stroke-width="5"/>')
    for index, row in enumerate(rows):
        if index % 2 != 0:
            continue
        y = ys[index + 1]
        height = row_heights[index + 1] + row_heights[index + 2]
        svg.append(
            f'<rect x="{xs[0]}" y="{y}" width="{col_widths[0]}" height="{height}" fill="#ffffff" stroke="#111" stroke-width="2"/>'
        )
        svg.append(
            f'<text x="{xs[0] + col_widths[0] / 2}" y="{y + height / 2 + 11}" text-anchor="middle" class="month">{html.escape(str(row["month_label"]))}</text>'
        )
    svg.append("</svg>\n")
    path.write_text("".join(svg), encoding="utf-8")
    return path


def _write_pack_index() -> Path:
    PACK_INDEX.write_text(
        "\n".join(
            [
                "# MDREP-FRONTEND-009 素材包",
                "",
                "## 簡報素材",
                "",
                "- 媒體類別請求與曝光占比：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.svg`",
                "- 簡報貼圖 PNG：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.png`",
                "- 數字表 CSV：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.csv`",
                "- 口徑說明：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.md`",
                "",
                "## 口徑摘要",
                "",
                "- 請求數包含店檔：`source = ssp3_api:pb0_request` / `request_including_padding`。",
                "- 曝光數不包含店檔：`source = ssp3_api` / `impress_excluding_padding`。",
                "- 一般媒體已排除 `monthly_zone_groups.group_id = 117`（子聯播網）創造的流量。",
                "- 知名媒體不排除 group 117。",
                "- 占比只在 `一般媒體` 與 `知名媒體` 間計算。",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return PACK_INDEX


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = _load_rows()
    paths = [_write_svg(rows), _write_csv(rows), _write_json(rows), _write_markdown(rows), _write_pack_index()]
    for path in paths:
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
