---
id: CARD-MDREPORT-DSP-WEEKLY-UNIFIED-FLOW-20260720
status: done
type: frontend
evidence_first: true
---

# DSP 週報單一路徑

## Root Question

如何讓 DSP 週報操作人員沿著單一路徑完成資料核對、聚合確認、訂單歸屬修正與匯出，不再理解 Tab3／Tab4，同時確保樞紐使用完整期間資料？

## 已知失敗證據

- `2026-07-13～2026-07-19` canonical 有 3,950 筆、執行金額 `1,095,262.59`。
- 畫面樞紐只顯示 `1,268.30`。
- 該數字精確等於期間 frame 的前 10 筆：創意廣告 `912.83`、一般廣告 `355.47`。
- 根因：Rawdata 預設 `rowLimit=10` 的 frame 在切換樞紐時未刷新；樞紐也沿用 Rawdata facet/filter 資料。

## 目標契約

- 使用者可見流程改為：`資料核對 → 聚合確認 → 歸屬修正與匯出`。
- 不再顯示 Tab3／Tab4 作為使用者概念；內部 route、canonical 與 delivery snapshot 可保留。
- Rawdata 維持唯讀，row limit 與 facet 只影響 Rawdata 顯示。
- 聚合確認必須使用所選完整週期全部 canonical rows，不受 Rawdata row limit 或 facet 影響。
- 從 Rawdata 切換聚合確認時必須重新抓取不限筆數的 period frame。
- 聚合確認後自動進入訂單歸屬修正；使用者不再看到「送到 Tab4」語意。
- 歸屬修正完成後可查看報表總覽、經銷商明細、北流追蹤並匯出。
- 既有訂單歸屬、零和、append-only 歷程與 export 契約不得退化。

## 不包含

- 不移除內部 `dsp_tab3`／`dsp_tab4` route key，以避免擴大 backend API 相容風險。
- 不修改 DSP API 抓數、帳密或 canonical schema。
- 不修改 SSP、Monthly、Performance Hub。
- 不 commit、push、deploy，除非使用者另行授權。

## Visual Route Contract

```yaml
visual_route: dense_ops_console
product_type: dsp_weekly_reporting_workflow
audience: internal_report_operators
primary_layout_move: single_step_navigation_with_dense_tables
information_density: high
type_scale: compact_operational
palette_strategy: reuse_existing_green_action_and_status_tokens
asset_strategy: real_tables_and_runtime_states_only
anti_patterns_to_avoid:
  - visible_tab3_tab4_jargon
  - duplicated_navigation_levels
  - card_in_card
  - rawdata_limit_leaking_into_aggregation
```

## Slices 與 Blocking Edges

### S1：完整期間聚合 seam

- 依賴：無；frontier。
- RED：Rawdata facet + 10 筆限制下，pivot 仍應收到完整 period frame。
- GREEN：將 Rawdata 顯示資料與非 Rawdata 工作區資料選擇拆開；subtab 切換觸發 frame refresh。
- 驗收：純函式測試、實際上週 DB 對帳、pivot browser assertion。

### S2：單一路徑資訊架構

- 依賴：S1。
- 行為：移除可見 Tab3／Tab4 名稱，改為資料核對、聚合確認、歸屬修正與匯出。
- 驗收：desktop/mobile screenshot 不出現 Tab3／Tab4 操作術語，主 action 清楚。
- TDD：純 copy/layout 不強制；以 browser user path 驗收。

### S3：完整使用者流程

- 依賴：S1、S2。
- 行為：完整週聚合 → 建立報表快照 → 訂單歸屬預覽／確認 → 報表／匯出。
- 驗收：Playwright、console、pageerror、requestfailed、核心金額與 row count。

### Checkpoints

- S1 完成後：frontend unit + typecheck。
- S2/S3 完成後：Python integration、frontend build、desktop/mobile browser evidence、`git diff --check`、completion gate。

## 成功標準

- 上週樞紐金額與 canonical 同期完整加總一致，不再是前 10 筆。
- 使用者畫面沒有 Tab3／Tab4 流程術語。
- 歸屬修正與匯出 user path 通過，既有零和與歷程測試全綠。
- 無 console error、pageerror、request failure。

## 證據路徑

- `.work/CARD-MDREPORT-DSP-WEEKLY-UNIFIED-FLOW-20260720/evidence/`
