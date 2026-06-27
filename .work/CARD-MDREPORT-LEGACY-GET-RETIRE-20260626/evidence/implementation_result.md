# CARD-MDREPORT-LEGACY-GET-RETIRE-20260626 evidence

## 退場策略
- 預設拒絕 `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand`。
- 拒絕狀態：`405 Method Not Allowed`。
- 拒絕錯誤碼：`LEGACY_GET_READS_DISABLED`。
- 回應 header：`Allow: POST`。
- 短期相容旗標：`MDREP_UI_ALLOW_LEGACY_GET_READS=1`。
- 下載例外：`GET /api/export/download` 保留。

## 驗證指令
```bash
.venv/bin/python -m py_compile app/ui_shell.py tests/test_ui_shell.py tests/test_link_policy.py
pnpm -C frontend build
pnpm -C frontend test:controller-guard
.venv/bin/python -m pytest tests/test_link_policy.py
.venv/bin/python -m pytest tests/test_ui_shell.py -k 'status or frame or media_demand or legacy_get or export_download'
rg -n "fetch_ssp_api|fetch_ssp_excluding_padding_api|fetch_ssp_ad_group_api|fetch_dsp_api" frontend/src frontend/dist
rg -n "api/status\\?|api/frame\\?|api/ssp/media-demand\\?|/\\?env=|/\\?root=|\\?manifest=|\\?workflow=|\\?main_tab=|\\?period_week_start=|\\?period_preset=|\\?row_limit=" README.md docs frontend/README.md frontend/src frontend/public frontend/dist app scripts
git diff --check
```

## 結果
- `py_compile`: pass
- `pnpm -C frontend build`: pass
- `pnpm -C frontend test:controller-guard`: pass, 33 tests
- `tests/test_link_policy.py`: pass, 2 tests
- `tests/test_ui_shell.py` selected subset: pass, 19 tests
- external fetch action 掃描：無命中
- long query URL 掃描：無命中
- `git diff --check`: pass
