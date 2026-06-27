# CARD-MDREPORT-LINK-POLICY-REVIEW-20260626 review result

## 結論
- 未發現阻塞問題。
- 前端 runtime read API 已改用 POST JSON body：`/api/status`、`/api/frame`、`/api/ssp/media-demand`。
- 瀏覽器頁面狀態仍可從 legacy query 讀取一次，但 `persistState()` 會寫入 `sessionStorage` 並用 `history.replaceState(..., window.location.pathname)` 清掉 query。
- 前端 `src` 與 `dist` 未殘留公司外部 API fetch action 字串。
- 後端 `/api/action` 預設拒絕 `fetch_ssp_api`、`fetch_ssp_excluding_padding_api`、`fetch_ssp_ad_group_api`、`fetch_dsp_api`，除非明確設定 `MDREP_UI_ALLOW_EXTERNAL_FETCH=1`。
- `GET /api/export/download` 保留作為下載例外。

## 驗證
```bash
pnpm -C frontend build
pnpm -C frontend test:controller-guard
.venv/bin/python -m pytest tests/test_link_policy.py
.venv/bin/python -m pytest tests/test_ui_shell.py -k 'ui_dispatch_rejects_external_fetch_actions_by_default or fetch_ssp_ad_group_api_cli_uses_runtime_command_contract or frame_endpoint_accepts_post_json_payload or ssp_media_demand'
rg -n "fetch_ssp_api|fetch_ssp_excluding_padding_api|fetch_ssp_ad_group_api|fetch_dsp_api" frontend/src frontend/dist
rg -n "api/status\\?|api/frame\\?|api/ssp/media-demand\\?|/\\?env=|/\\?root=|\\?manifest=|\\?workflow=|\\?main_tab=|\\?period_week_start=|\\?period_preset=|\\?row_limit=" README.md docs frontend/README.md frontend/src frontend/public frontend/dist app scripts
git diff --check
```

## 結果
- `pnpm -C frontend build`: pass
- `pnpm -C frontend test:controller-guard`: pass, 33 tests
- `tests/test_link_policy.py`: pass, 2 tests
- `tests/test_ui_shell.py` selected subset: pass, 7 tests
- 兩個 `rg` 掃描：無命中
- `git diff --check`: pass

## 剩餘風險
- 後端仍保留 `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand` legacy 相容 handler；本卡驗收到前端與文件不再使用長 GET query。若政策要後端也拒絕這三個 GET，需要另行收斂 API 相容性。
