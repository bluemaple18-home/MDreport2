---
id: CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718-result
status: completed
type: result
---

# Result

## 結論

已完成 DSP Tab4 訂單級歸屬修正。Rawdata 金額與 API 原始欄位不回寫；最新有效歷程決定整張訂單的最終歸屬，並同步供 Pivot、Tab4 與匯出重算。

## 已驗證

- `tests/test_dsp_order_attribution.py` + `tests/test_phase2_services.py`：39 passed；一般 sandbox 下 browser case 1 skipped，另以 localhost 權限獨立執行 1 passed。
- `tests/test_ui_shell.py` 相關篩選：5 passed、3 skipped、60 deselected。
- `pnpm --dir frontend run test:controller-guard`：44 passed。
- `pnpm --dir frontend run build`：typecheck 與 Vite production build 通過。
- `git diff --check`：通過。
- 驗證包含整張訂單跨日期永久歸屬、排除／還原、金額不變、零和 impact、交付 token 更新、歷程、路由限制與排除後 Tab4 不認列。

## 未驗證及原因

- 無。Browser acceptance 已使用動態完整 `last_week` 修正並通過。

## 剩餘風險

- 未執行 commit、push 或 deploy。
