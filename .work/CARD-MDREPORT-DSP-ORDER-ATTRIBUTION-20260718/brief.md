---
id: CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718
status: in_progress
type: implementation
evidence_first: true
---

# DSP 訂單歸屬修正

## Root Question

如何讓使用者只在 DSP Tab4 修正整張訂單的最終經銷商或排除狀態，同時保持 Rawdata 金額不變、所有週期一致、可追溯且可還原？

## 目標契約

- Rawdata 金額與 API 原始欄位不得被人工改寫。
- 一張訂單只能有一個最終歸屬：既有經銷商或排除區；不按金額或時間拆分。
- 訂單鍵使用 DSP API `campaign_id` 對應的 `訂單`，資料庫鍵需包含 workflow/source 邊界以避免碰撞。
- 人工修正永久套用整張訂單；日後抓到相同訂單的新列仍沿用最新有效歸屬。
- 歷史採 append-only；查詢以最新有效修正為準，支援還原。
- Rawdata 唯讀顯示原始經銷商、最終經銷商與人工修正標記。
- Pivot、Tab4 與 Excel 一律依最終經銷商聚合。
- Tab4 可展開目前週期的訂單，支援單選／多選、指定既有經銷商、設為排除、取消排除。
- 修改先形成草稿並顯示本週來源／目標金額差異；確認後才生效。
- 確認畫面提示同一訂單其他週期也會同步套用。
- 修正原因必填：經銷商歸屬判斷錯誤／應排除但未排除／不應排除／其他；其他需文字說明。
- 不提供自由修改金額；金額永遠由 Rawdata 加總。
- 能進入 DSP 工作台的使用者皆可操作；不新增角色系統或獨立管理頁。
- 每次 export 以當下最新有效歸屬重新產生新 workbook。

## 不包含

- 不改 DSP API 抓數協議或帳密流程。
- 不建立獨立訂單歸屬管理頁。
- 不新增自由金額調整、按時間拆單或按金額拆單。
- 不修改 SSP、Monthly 與 Performance Hub 行為。
- 不 commit、push 或 deploy。

## Visual Route Contract

```yaml
visual_route: dense_ops_console
product_type: reporting_workbench
audience: DSP 週報操作人員
primary_layout_move: 在既有 Tab4 經銷商聚合表上提供可展開的訂單歸屬編修抽屜
information_density: high_but_scannable
type_scale: reuse_existing_workspace_scale
palette_strategy: reuse_existing_tokens_with_warning_and_success_states
asset_strategy: no_new_assets
anti_patterns_to_avoid:
  - 自由輸入金額
  - card_in_card
  - 新增獨立管理頁
  - 隱藏全週期影響
```

## Slices 與 Blocking Edges

### S1：訂單歸屬資料契約與查詢

- 依賴：無；目前 frontier。
- 行為：建立 append-only 歷史、最新有效歸屬、原始／最終欄位疊加與還原。
- 驗收：資料層測試證明 API refresh 不洗掉修正、不同日期同訂單一致、歷史可還原。
- TDD：RED → GREEN。

### S2：Tab4 草稿與確認 API

- 依賴：S1。
- 行為：列出週期內按經銷商分組的訂單、批次預覽差異、確認／排除／還原。
- 驗收：action/frame 整合測試；不合法經銷商、缺原因、空訂單、跨 workflow 必須 fail loud。
- TDD：RED → GREEN。

### S3：Tab4 使用者流程

- 依賴：S2。
- 行為：展開訂單、批次選擇、目標歸屬、原因、差異預覽、確認與還原；不出現金額輸入。
- 驗收：前端測試、build/typecheck 與 browser user path。

### Checkpoint

- S1 + S2 完成後跑受影響 Python 測試、schema/transaction/recompute gate，再進 S3。
- S3 完成後跑完整 frontend gate、browser evidence、`git diff --check` 與 diff scope review。

## 成功標準

- 修改整張訂單歸屬後，總金額不變，來源經銷商等額減少、目標經銷商等額增加。
- 排除／取消排除只改最終歸屬，不改 Rawdata 金額。
- 相同訂單跨日期與後續 API refresh 持續使用最新有效歸屬。
- Rawdata 可看原始／最終歸屬；Pivot、Tab4、Excel 使用最終歸屬。
- 批次修改逐訂單留下歷史，任一訂單可還原。
- Browser path、console、pageerror、request failure 證據齊全。

## 證據路徑

- `.work/CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718/evidence/`
