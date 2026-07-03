# CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703

## 任務ID
CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703

## 卡片類型｜派工對象
review｜另一個 Codex 對話

## 請讀
- `<repo-root>/frontend/public/ad-format-performance-hub/index.html`
- `<repo-root>/frontend/public/multiforce-data/monthly-performance.json`
- `<repo-root>/frontend/public/multiforce-data/standalone-data.js`
- `<repo-root>/frontend/package.json`
- `<repo-root>/tests/test_monthly_performance_data.py`
- `<repo-root>/Holmes-Design-Guideline.md` 若 repo 內存在；若不存在，請以既有 Holmes token / DSP UI 元件風格為準

## 任務目的
獨立 review「廣告形式成效動圖頁面」的知名媒體清單 popup 是否符合需求、資料契約與視覺互動標準。

## 驗收範圍
- 創意型每個廣告形式分類的 section header 是否仍顯示「可投放的知名網站」摘要。
- 超過摘要數量時，清單是否以 popup 呈現，不再把完整名單直接撐爆 section header。
- popup 標題是否帶入目前廣告形式分類，例如 `文中300x250 可投放的知名網站`。
- popup 清單是否依網站名稱去重、排序，且數量文案與實際項目一致。
- popup 是否有遮罩、置中、右上關閉鍵、點遮罩關閉、Esc 關閉。
- 開啟 popup 時背景是否不可滾動；清單若過長，應只在 popup 內部滾動。
- desktop 欄數是否依網站數量動態調整；mobile 是否維持 2 欄且不爆版。
- 遮罩層級是否為 popup > 遮罩 > 原頁面內容，原 summary 不應浮在遮罩上造成重複文案。
- `media_quality` key 不可被改名；資料源應仍使用既有 `performance.famousSites` / SSP raw data 衍生結果。

## 不包含項目
- 不重新拉 SSP raw data。
- 不改月報資料流。
- 不改 `media_quality` API key / DB 欄位命名。
- 不評估知名媒體商業分類是否正確。
- 不 commit、不 push、不 deploy。

## 建議驗證指令
```bash
pnpm -C frontend build
.venv/bin/python -m pytest tests/test_monthly_performance_data.py -q
git diff --check
```

## Browser 驗證建議
請用 Playwright 或 chrome-devtools-mcp 驗證 `frontend/public/ad-format-performance-hub/index.html`：

1. 開啟頁面。
2. 切到 `創意型`。
3. 開啟第一個 `details.famous-sites summary`。
4. 檢查 console / pageerror / requestfailed。
5. 檢查 popup 標題包含該 section 的廣告形式分類。
6. 檢查 body 有鎖滾動狀態。
7. 檢查遮罩與 popup z-index，並用 `elementFromPoint` 確認原 summary 沒有浮在遮罩上。
8. 截 desktop 與 mobile 圖。

## 成功標準
- 驗證指令通過。
- desktop / mobile 實際畫面沒有破版、重複文案、原頁面浮在遮罩上、關閉鍵不可見等問題。
- popup title 能說明「哪個廣告形式分類」可投放哪些知名網站。
- 點遮罩、右上關閉鍵、Esc 都能關閉 popup，且關閉後背景滾動恢復。
- review 結論能說清楚剩餘風險。

## 失敗條件 / blocker
- popup 開啟時背景仍可滾，或頁面滾動後找不到 popup。
- popup 沒有關閉鍵，或關閉鍵不明顯。
- popup title 仍只有泛用 `可投放的知名網站`，看不出是哪個分類。
- 原 section summary 或其他卡片浮在遮罩之上。
- 網站數量文案與實際清單不一致。
- `media_quality` 被改名或資料契約被破壞。

## 證據路徑
- `<repo-root>/.work/CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703/evidence/`
