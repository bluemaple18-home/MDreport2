# MDREP-FRONTEND-009 素材包

## 簡報素材

- 媒體類別請求與曝光占比：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.svg`
- 簡報貼圖 PNG：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.png`
- 數字表 CSV：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.csv`
- 口徑說明：`artifacts/presentation_media_quality_mix_202602_202604/media_quality_mix_2026_02_04.md`

## 口徑摘要

- 請求數包含店檔：`source = ssp3_api:pb0_request` / `request_including_padding`。
- 曝光數不包含店檔：`source = ssp3_api` / `impress_excluding_padding`。
- 一般媒體已排除 `monthly_zone_groups.group_id = 117`（子聯播網）創造的流量。
- 知名媒體不排除 group 117。
- 占比只在 `一般媒體` 與 `知名媒體` 間計算。
