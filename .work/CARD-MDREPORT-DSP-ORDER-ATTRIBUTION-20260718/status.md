---
id: CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718-status
status: completed
type: status
---

# Status

## Root Question

如何在不改 Rawdata 金額的前提下，讓 Tab4 修正整張訂單的永久最終歸屬？

## 目前狀態

- 訂單級永久歸屬、排除、還原與 append-only 歷程完成。
- Tab4 已加入勾選訂單、目標歸屬、原因、零和預覽與確認操作。
- DSP Rawdata 已改為唯讀；Tab4／匯出依最新歸屬重算。
- 自動測試、前端 build 與 diff check 完成。

## Blocker

- Browser acceptance 已改用動態完整 `last_week`，Rawdata 唯讀、Tab4 歸屬預覽／確認／歷程與 Tab4 匯出皆通過。

## Fork

- 無。

## 限制

- 不動既有無關 dirty files。
- 不 commit、push、deploy。

## 下一步

- 無。

## 等待條件

- 無。
