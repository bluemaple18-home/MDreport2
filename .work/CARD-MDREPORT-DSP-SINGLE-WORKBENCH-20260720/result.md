---
id: CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720-result
status: done
type: result
---

# Result

## 完成摘要

- 移除 DSP 三步驟與所有使用者可見的資料核對／聚合確認關卡。
- DSP 預設、舊 query 與舊 session route 一律進入單頁週報工作台。
- 新週期會自動以內部相容 route 建立完整資料報表快照，不需要使用者手動確認唯讀頁面。
- 第一屏直接顯示本週認列總額、經銷商金額、訂單數、人工修正數與匯出動作。
- 訂單歸屬修正固定在同頁；原始訂單、聚合報表、經銷商明細、北流追蹤與版本資訊改為按需展開。
- 修正手機 grid intrinsic width，資料表留在內部捲動，不再把工作台撐出 viewport。

## 驗證結果

- `pnpm --dir frontend run test:controller-guard`：46 passed。
- `pnpm --dir frontend run build`：通過。
- `.venv/bin/python -m pytest tests/test_dsp_order_attribution.py -q -rs`：8 passed。
- `.venv/bin/python -m pytest tests/test_phase2_services.py -q -rs`：32 passed。
- `git diff --check`：通過。
- `devflow_completion_gate`（`completion_status=done`、`contract_change=true`）：全部階段通過。
- Mini host：重新安裝 `com.mattkuo.mdreport.ui-shell`，`http://192.168.9.188:8510/` 已啟動；Host 回傳最新 build assets `index-8F6eBJz5.js`／`index-Dz061R1m.css`。
- Browser fixture user path：舊 Rawdata URL 直接進單頁工作台；12 張訂單／總額 45；自動報表快照可匯出；整張 ORDER-1 改歸經銷商 B；零和預覽 `45 → 45`、A `-25`、B `+25`；歷程寫入成功。此 fixture 只證明修改行為，不作實際資料畫面證據。
- 真實資料 browser acceptance：直接讀取 `data/mdrep.sqlite` 的 `2026-07-13～2026-07-19`，畫面顯示總額 `1,095,262.59`、187 張訂單、5 個歸屬與 5 列經銷商金額；`/api/action` 次數為 0，未執行歸屬修改、匯出或 snapshot 寫入。
- Browser evidence：listeners 均在 navigation 前註冊；console error、pageerror、requestfailed 皆為空；390px viewport 的匯出按鈕 bounding box 與 document scroll width 均通過。
- 真實資料截圖：`evidence/single-workbench-real-data-desktop.png`、`evidence/single-workbench-real-data-mobile.png`。
- 真實資料結構化證據：`evidence/browser-real-data.json`。
- Host browser acceptance 直接以 port `8510` 執行，console/pageerror/requestfailed 均空，`/api/action=0`。

## Visual Acceptance

- Route：dense ops console；第一屏直接回答總額、歸屬與主要動作。
- Desktop：pass；Mobile：pass；以真實經銷商與金額確認無 stepper、重複 tabs、文字爆版或主要 action 裁切。
- 查證表格允許容器內水平捲動，但不造成文件水平溢出。

## 剩餘風險

- Mini host 已 reload 並以正式週資料完成唯讀 browser 驗收；尚待使用者端人工確認畫面。
- 本次未 commit、push 或修改正式報表資料；內部 route 與 delivery snapshot 名稱仍保留作為相容層。
