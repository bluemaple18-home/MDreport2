# CARD-MDREPORT-LINK-POLICY-REVIEW-20260626

## 任務ID
CARD-MDREPORT-LINK-POLICY-REVIEW-20260626

## 卡片類型｜派工對象
review｜另一個 Codex 對話

## 請讀
- `<repo-root>/README.md`
- `<repo-root>/frontend/README.md`
- `<repo-root>/docs/RELEASE_SOP.md`
- `<repo-root>/app/ui_shell.py`
- `<repo-root>/frontend/src/api/runtimeApi.ts`
- `<repo-root>/frontend/src/state/runtimeContract.ts`
- `<repo-root>/frontend/src/components/workspaces/sspAdGroupMonitor.tsx`
- `<repo-root>/tests/test_link_policy.py`
- `<repo-root>/tests/test_ui_shell.py`

## 任務目的
獨立驗收「前端頁面不再用長 GET query 承載 runtime/page state，且頁面不能觸發公司外部 DSP/SSP API」是否真的閉環。

## 驗收範圍
- Runtime read APIs 是否改為 POST JSON body：
  - `/api/status`
  - `/api/frame`
  - `/api/ssp/media-demand`
- 瀏覽器網址列是否只保留乾淨 path，不再持續寫入 `root/env/manifest/workflow/main_tab/sub_tab/period/row_limit/filter`。
- `frontend/src` 與 `frontend/dist` 是否不含外部抓數 action：
  - `fetch_ssp_api`
  - `fetch_ssp_excluding_padding_api`
  - `fetch_ssp_ad_group_api`
  - `fetch_dsp_api`
- `/api/action` 是否預設拒絕 UI 觸發 external fetch，除非明確設定 `MDREP_UI_ALLOW_EXTERNAL_FETCH=1`。
- CLI 抓數能力是否仍保留，不被 UI gate 誤傷。
- `GET /api/export/download` 是否仍可作為下載例外。

## 不包含項目
- 不重新評估商業閥值是否合理，例如 SSP threshold/day_limit 預設值。
- 不推公司、不 commit、不 deploy。
- 不移除 CLI 抓數指令。

## 建議驗證指令
```bash
pnpm -C frontend build
pnpm -C frontend test:controller-guard
.venv/bin/python -m pytest tests/test_link_policy.py
.venv/bin/python -m pytest tests/test_ui_shell.py -k 'ui_dispatch_rejects_external_fetch_actions_by_default or fetch_ssp_ad_group_api_cli_uses_runtime_command_contract or frame_endpoint_accepts_post_json_payload or ssp_media_demand'
git diff --check
```

## 額外掃描
```bash
rg -n "fetch_ssp_api|fetch_ssp_excluding_padding_api|fetch_ssp_ad_group_api|fetch_dsp_api" frontend/src frontend/dist
rg -n "api/status\\?|api/frame\\?|api/ssp/media-demand\\?|/\\?env=|/\\?root=|\\?manifest=|\\?workflow=|\\?main_tab=|\\?period_week_start=|\\?period_preset=|\\?row_limit=" README.md docs frontend/README.md frontend/src frontend/public frontend/dist app scripts
```

## 成功標準
- 上述驗證指令通過。
- 額外掃描無命中。
- Review 能說清楚：
  - 哪些 GET 被改成 POST。
  - 哪些狀態仍可從 legacy query 讀取，但會被清掉。
  - 哪個 GET 例外仍保留，理由是下載。
  - UI external fetch 預設被後端拒絕。

## 失敗條件 / blocker
- `frontend/dist` 還殘留舊 bundle 或 external fetch action。
- 頁面仍能按出公司 DSP/SSP API fetch。
- 手動 POST `/api/action` 不設 `MDREP_UI_ALLOW_EXTERNAL_FETCH=1` 仍能觸發 external fetch。
- SOP/README 還教使用長 runtime query URL。

## 證據路徑
- `<repo-root>/.work/CARD-MDREPORT-LINK-POLICY-REVIEW-20260626/evidence/`
