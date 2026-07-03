# 媒體類別請求與曝光占比素材

## 口徑

- 月份：2026-02 至 2026-06（輸出 DB 中同時具備請求與曝光來源的全部月份）。
- 請求數：包含店檔，取 `monthly_report_rows.source = ssp3_api:pb0_request` 的 `request_including_padding`。
- 曝光數：不包含店檔，取 `monthly_report_rows.source = ssp3_api` 的 `impress_excluding_padding`。
- 一般媒體：已排除 `monthly_zone_groups.group_id = 117`（子聯播網）創造的流量。
- 知名媒體：不排除 group 117。
- 占比：只在 `一般媒體` 與 `知名媒體` 兩類之間計算。
- 2026-02 至 2026-03 已先用 `backfill-monthly-media-quality` 回填 `media_quality`；該命令只更新 site/media_quality，不改指標值。

## 表格

| 月份 | 指標 | 一般媒體 | 占比 | 知名媒體 | 占比 |
|---|---:|---:|---:|---:|---:|
| Jun | 請求數 | 1,003,102,920 | 88% | 137,099,113 | 12% |
| Jun | 曝光數 | 127,464,861 | 81% | 30,657,633 | 19% |
| May | 請求數 | 1,080,667,208 | 87% | 154,486,327 | 13% |
| May | 曝光數 | 129,640,044 | 81% | 30,133,583 | 19% |
| Apr | 請求數 | 1,077,921,080 | 90% | 124,978,659 | 10% |
| Apr | 曝光數 | 127,267,294 | 83% | 25,483,592 | 17% |
| Mar | 請求數 | 983,632,045 | 89% | 125,991,420 | 11% |
| Mar | 曝光數 | 152,338,278 | 85% | 26,152,930 | 15% |
| Feb | 請求數 | 921,000,044 | 89% | 113,239,518 | 11% |
| Feb | 曝光數 | 120,280,124 | 79% | 32,273,792 | 21% |

## 檔案

- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.svg`
- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.png`
- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.csv`
- `artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.json`
