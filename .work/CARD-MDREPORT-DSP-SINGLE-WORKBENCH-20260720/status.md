---
id: CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720-status
status: done
type: status
---

# Status

## Root Question

如何移除沒有操作意義的唯讀流程關卡，讓 DSP 週報成為可直接修正與匯出的單頁工作台？

## 目前狀態

- S1～S3 已完成：DSP 舊 route 會直接進單頁工作台，完整週資料與報表快照自動準備。
- 第一屏直接顯示本週總額、經銷商彙總、歸屬修正與主要匯出動作；查證資料改為 disclosure。
- 前端契約 46/46、DSP integration 8/8、服務測試 32/32、production build、browser user path 與 `git diff --check` 均通過。
- 桌機／手機 screenshot 已產出；無 console error、pageerror、request failure，匯出按鈕與頁面寬度均落在 390px viewport 內。
- 已補真實 `data/mdrep.sqlite` 截圖：上週總額 `1,095,262.59`、187 張訂單、5 個歸屬；只送 status/frame，`/api/action=0`。
- 已重新安裝並啟動 `com.mattkuo.mdreport.ui-shell`；Mini host `192.168.9.188:8510` 使用最新前端 assets，Host browser acceptance 通過。

## Blocker

- 無。

## Fork

- 無。

## 下一步

- 等待使用者重新整理 Mini host 畫面；程式仍未 commit／push。

## 等待條件

- 無；本卡實作與驗證完成。

## 限制

- 不 deploy、不 commit、不修改正式資料與無關 dirty files。
