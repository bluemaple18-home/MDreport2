---
id: current
status: implementation_passed
type: handoff
source_workspace: .work/CARD-MDREPORT-LEGACY-GET-RETIRE-20260626
---

# Handoff

## Root Question
MDreport runtime read API 是否已完成 POST-only policy，且後端 legacy GET read endpoints 是否已明確退場？

## Current Status
- 本機實作已完成，未 commit、未 push、未 deploy。
- Legacy GET retire 實作與驗證已通過。
- Review 卡：`.work/CARD-MDREPORT-LINK-POLICY-REVIEW-20260626/`
- Review 證據：`.work/CARD-MDREPORT-LINK-POLICY-REVIEW-20260626/evidence/review_result.md`
- Legacy GET 收斂卡：`.work/CARD-MDREPORT-LEGACY-GET-RETIRE-20260626/`
- Legacy GET 收斂證據：`.work/CARD-MDREPORT-LEGACY-GET-RETIRE-20260626/evidence/implementation_result.md`
- Runtime read API 已改成 POST JSON body：`/api/status`、`/api/frame`、`/api/ssp/media-demand`。
- `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand` 預設回 `405 Method Not Allowed`，錯誤碼 `LEGACY_GET_READS_DISABLED`。
- 短期相容旗標保留：`MDREP_UI_ALLOW_LEGACY_GET_READS=1`。
- 前端頁面狀態改存在 `sessionStorage`；legacy query 只讀取相容，之後清掉網址列。
- `frontend/src` 與 `frontend/dist` 沒有殘留 external fetch action 字串。
- 後端 `/api/action` 預設拒絕 UI 觸發 external fetch，除非明確設定 `MDREP_UI_ALLOW_EXTERNAL_FETCH=1`。
- CLI 抓數能力保留；`GET /api/export/download` 保留作下載例外。

## Verification
- `pnpm -C frontend build`
- `pnpm -C frontend test:controller-guard`
- `.venv/bin/python -m pytest tests/test_link_policy.py`
- `.venv/bin/python -m pytest tests/test_ui_shell.py -k 'status or frame or media_demand or legacy_get or export_download'`
- `git diff --check`
- `.venv/bin/python -m py_compile app/ui_shell.py tests/test_ui_shell.py tests/test_link_policy.py`
- 兩個 `rg` 掃描，無命中。

## Blocker
無。

## Fork
- 可選 fork：若政策要完全移除 legacy GET handler 與 `MDREP_UI_ALLOW_LEGACY_GET_READS` flag path，可另開移除相容層卡。
- 目前採保守退場：預設拒絕，明確 flag 才允許短期相容。

## Next Step
由 PM 決定是否進入 commit / PR / deploy。建議 commit 前再跑一次：

```bash
pnpm -C frontend build
pnpm -C frontend test:controller-guard
.venv/bin/python -m pytest tests/test_link_policy.py
.venv/bin/python -m pytest tests/test_ui_shell.py -k 'status or frame or media_demand or legacy_get or export_download'
git diff --check
```

## Waiting Conditions
- 等待是否提交、發 PR 或部署的決策。
- 等待是否另開完全移除 legacy GET 相容旗標卡。

## Limits
- 不要把本地絕對路徑寫入可複製命令或文件。
- 不要移除 CLI 抓數指令。
- 不要把 `GET /api/export/download` 當成違規，這是下載例外。
- `.work/CARD-MDREPORT-BOT-COUNT-DISCOVERY-20260624/` 是既有未追蹤資料夾，本輪未處理。
