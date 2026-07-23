---
id: CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720
status: done
type: frontend
evidence_first: true
---

# DSP 週報單頁工作台

## Root Question

如何讓使用者進入 DSP 後直接看到可判斷、可修正、可匯出的週報結果，而不是被迫通過兩個唯讀流程關卡？

## 目標契約

- DSP 不顯示 stepper、資料核對或聚合確認等必經流程。
- 選定週期後自動取得完整期間資料並準備報表快照。
- 第一屏直接顯示經銷商金額總覽、訂單歸屬修正與匯出動作。
- 沒有歸屬問題時可直接匯出；有問題時以整張訂單改歸屬，確認後所有彙總重新計算。
- 原始訂單、聚合明細、經銷商明細與北流追蹤降為按需展開的查證資訊，不是流程關卡。
- 內部 `dsp_tab3`、`dsp_tab4` 與 delivery snapshot 契約可保留，避免擴大後端相容風險。

## 不包含

- 不改 DSP canonical schema、抓數來源、帳密或 SSP／Monthly 流程。
- 不把金額改成可手動輸入。
- 不 commit、push、deploy 或修改正式資料。

## Visual Route Contract

```yaml
visual_route: dense_ops_console
product_type: dsp_weekly_reporting_workbench
audience: internal_report_operators
primary_layout_move: single_page_summary_action_detail_disclosures
information_density: high
type_scale: compact_operational
palette_strategy: existing_green_action_tokens_with_neutral_surfaces
asset_strategy: real_distributor_totals_and_order_tables
anti_patterns_to_avoid:
  - stepper_as_navigation
  - read_only_views_as_mandatory_gates
  - duplicated_tabs
  - card_in_card
  - manual_amount_editing
```

## Slices 與 Blocking Edges

### S1：DSP 單一入口

- Frontier；無依賴。
- DSP 預設與切換後直接進內部報表 route，移除使用者可見 stepper。
- 驗收：runtime contract test、typecheck。

### S2：單頁工作台

- 依賴 S1。
- 在同頁呈現經銷商總覽、歸屬修正、主要匯出動作；查證資料使用 disclosure。
- 純 UI 結構調整，跳過 TDD，以 browser user path 驗收。

### S3：自動準備與完整操作

- 依賴 S1、S2。
- delivery snapshot 在需要時自動準備；無修改可直接匯出，有修改可預覽、確認、重算。
- 驗收：Python integration、Playwright desktop/mobile、console/network/pageerror。

## Checkpoints

- S1 後跑 frontend contract tests。
- S2/S3 後跑 build、DSP integration、browser acceptance、`git diff --check`、completion gate。

## 成功標準

- 使用者不需理解或點擊任何資料核對／聚合確認流程。
- 第一屏可直接回答「各經銷商多少錢、要不要改訂單、能不能匯出」。
- 原始訂單與聚合內容仍可查證，但預設不阻礙操作。
- 歸屬修正保持總額零和、整張訂單與 append-only 歷程。
- 桌機與手機無文字爆版、頁面水平溢出、console error、pageerror 或 request failure。

## 證據路徑

- `.work/CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720/evidence/`
