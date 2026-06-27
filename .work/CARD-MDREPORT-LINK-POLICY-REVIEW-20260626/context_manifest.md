# Context Manifest

## 主要修改檔
- `README.md`
- `docs/RELEASE_SOP.md`
- `frontend/README.md`
- `app/ui_shell.py`
- `frontend/src/App.tsx`
- `frontend/src/api/runtimeApi.ts`
- `frontend/src/components/workspaces/sspAdGroupMonitor.tsx`
- `frontend/src/shell/MainWorkspaceRenderer.tsx`
- `frontend/src/shell/useAppShellController.ts`
- `frontend/src/state/runtimeContract.ts`
- `frontend/src/state/useRuntimeStore.ts`
- `frontend/src/types.ts`
- `frontend/tests/runtimeContractEnvOverride.test.ts`
- `tests/test_link_policy.py`
- `tests/test_ui_shell.py`
- `frontend/pnpm-workspace.yaml`

## 關鍵行為
- Runtime state 不再持續寫入 URL；`persistState` 只寫 session storage 並清 query。
- Read APIs 改為 POST JSON body。
- Legacy query 仍可讀取以相容舊入口，但讀取後會清掉網址列。
- UI 端移除 SSP ad group external fetch 入口。
- Backend UI dispatch 預設拒絕 external fetch actions。

## 自驗證已跑
- `pnpm -C frontend build`
- `pnpm -C frontend test:controller-guard`
- `.venv/bin/python -m pytest tests/test_link_policy.py tests/test_ui_shell.py -k 'link_policy or ui_dispatch_rejects_external_fetch_actions_by_default or fetch_ssp_ad_group_api_cli_uses_runtime_command_contract or frame_endpoint_accepts_post_json_payload or ssp_media_demand'`
- `git diff --check`
- `.venv/bin/python -m py_compile app/ui_shell.py tests/test_link_policy.py`

## 不要誤判
- `GET /api/export/download` 是下載例外，不是這次要消滅的舊式 runtime state URL。
- CLI 的 `fetch-*` 指令保留，是維運/排程入口。
- 後端保留 GET handler 是相容舊工具，不代表前端主流程仍使用 GET query。
