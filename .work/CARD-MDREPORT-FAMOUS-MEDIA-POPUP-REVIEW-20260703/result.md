# Result

## Review 結論
GO. 先前 P2 finding 已修復並複驗通過。

Popup 的互動、遮罩、置中、鎖背景滾動、關閉方式、數量文案、資料契約與清單排序皆符合卡片需求。

## 修復更新
- P2 已修復：`frontend/public/ad-format-performance-hub/index.html` 的 `famousSitesForSection()` 現在會在去重後以 `localeCompare(..., "zh-Hant")` 依網站名稱排序。
- 已重跑 Playwright browser 驗收，`browser-popup-result.json` 顯示 desktop / mobile 的 `isSorted` 皆為 `true`。
- 已重跑 `pnpm -C frontend build`、`.venv/bin/python -m pytest tests/test_monthly_performance_data.py -q`、`git diff --check`，皆通過。

## Findings
- [Closed P2] 知名網站清單只去重、未排序 - `frontend/public/ad-format-performance-hub/index.html:1447`
  `famousSitesForSection()` 以 `Set` 去重後直接依 item / data 出現順序 `push`，最後 `return sites`。Playwright 實測第一個 popup 共有 16 個唯一網站，但 `isSorted: false`，清單順序為 `Basketball Top5`, `Hami任務牆-mobile`, ... 後面才出現 `Plurk_Mobile`、`台視新聞` 等。建議在 return 前依站名排序，例如使用 `sites.sort((a, b) => a.localeCompare(b, "zh-Hant"))`，並讓 summary 與 popup 共用排序後結果。
  修復後已複驗：`frontend/public/ad-format-performance-hub/index.html:1458` 回傳排序後陣列，Playwright evidence 顯示 desktop / mobile `isSorted: true`。

## 已驗收項目
- `pnpm -C frontend build` 通過。
- `.venv/bin/python -m pytest tests/test_monthly_performance_data.py -q` 通過。
- `git diff --check` 通過。
- Browser 驗收：desktop 1440x1000、mobile 390x844。
- `console` / `pageerror` / `requestfailed` 皆無異常。
- Popup title 帶入分類：`文中300x250 可投放的知名網站`。
- 數量文案與項目一致：`共 16 個網站`，實際 16 個，去重後 16 個。
- 開啟 popup 時 `body.famous-sites-modal-open` 生效。
- 關閉鍵、Esc、遮罩點擊皆可關閉，關閉後 body 鎖滾動狀態解除。
- Desktop popup > backdrop > 原頁面內容；`elementFromPoint` 確認原 summary 被遮罩覆蓋。
- Desktop 動態欄數為 4 欄；mobile 維持 2 欄且未爆版。
- `media_quality` key 未被改名；資料仍使用 `performance.famousSites`。

## 證據
- `.work/CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703/evidence/review_popup_playwright.py`
- `.work/CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703/evidence/browser-popup-result.json`
- `.work/CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703/evidence/desktop-popup.png`
- `.work/CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703/evidence/mobile-popup.png`

## 剩餘風險
- Full-page screenshot 會顯示 viewport 下方未被 fixed backdrop 覆蓋的長頁內容；實際 viewport 層級已用 DOM hit-test 驗證，未判為 blocker。
- 本輪未重新拉 SSP raw data，符合卡片 non-goal；只驗證目前 repo 內資料與前端呈現。
