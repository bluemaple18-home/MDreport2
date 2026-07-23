---
id: CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718-verification
status: complete
type: evidence
---

# Verification

## Automated

- `.venv/bin/python -m pytest tests/test_dsp_order_attribution.py tests/test_phase2_services.py -q` → 39 passed, 1 browser skipped under restricted socket sandbox
- `.venv/bin/python -m pytest tests/test_ui_shell.py -k 'tab4 or dsp_export or collect_workflow_frame or rawdata' -q` → 5 passed, 3 skipped
- `pnpm --dir frontend run test:controller-guard` → 44 passed
- `pnpm --dir frontend run build` → passed
- `git diff --check` → passed

## Browser Acceptance

- Root question：Tab4 是否能在真實瀏覽器完成整張訂單的零和歸屬修正。
- Fix：fixture 改用依執行日動態計算的完整 `last_week`，與 delivery period 一致。
- Attribution flow：localhost 隔離環境 1 passed；驗證 Rawdata 唯讀、Tab4 解鎖、勾選訂單、`35 → 35`、A `-25`、B `+25`、確認與歷程 1 筆。
- Export flow：localhost 隔離環境 1 passed；驗證 frame/action/download 均保持同一完整週期。
- Browser evidence hooks：console errors `[]`、page errors `[]`、request failures `[]`。
- Blocker：無。
- Fork：無。
- Current state：PASS。
- Waiting condition：無。
- Limits：使用隔離暫存 DB，沒有觸碰正式資料，沒有 deploy。
