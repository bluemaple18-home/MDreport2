# CARD-MDREPORT-LEGACY-GET-RETIRE-20260626

## 任務ID
CARD-MDREPORT-LEGACY-GET-RETIRE-20260626

## 卡片類型｜派工對象
implementation / review｜下一段 Codex 或另一個對話

## 請讀
- `<repo-root>/.work/current/handoff.md`
- `<repo-root>/.work/CARD-MDREPORT-LINK-POLICY-REVIEW-20260626/result.md`
- `<repo-root>/app/ui_shell.py`
- `<repo-root>/frontend/src/api/runtimeApi.ts`
- `<repo-root>/tests/test_link_policy.py`
- `<repo-root>/tests/test_ui_shell.py`
- `<repo-root>/README.md`
- `<repo-root>/docs/RELEASE_SOP.md`

## 任務目的
收斂後端 legacy GET read endpoints，讓 runtime read API 不只前端不用 GET query，也在後端逐步拒絕或明確退場。

## 背景
上一張卡已完成：
- 前端 `/api/status`、`/api/frame`、`/api/ssp/media-demand` 改用 POST JSON body。
- 前端狀態不再寫入 URL，改放 `sessionStorage`。
- UI 不能觸發公司外部 API，後端 `/api/action` 也預設拒絕 external fetch actions。

剩餘風險：
- `app/ui_shell.py` 仍保留 `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand` legacy 相容 handler。

## 驗收範圍
- 評估並實作三個 read endpoints 的 GET 退場策略：
  - `GET /api/status`
  - `GET /api/frame`
  - `GET /api/ssp/media-demand`
- 更新測試，確認 GET 預設不再被 runtime read endpoints 接受，或只在明確 legacy flag 下接受。
- 文件同步說明 POST-only read API policy。
- 確認 `GET /api/export/download` 仍保留為下載例外。

## 建議策略
優先採用保守退場：
- 預設拒絕 legacy GET read endpoints，回 `405 Method Not Allowed` 或明確錯誤碼。
- 如需短期相容，可設明確環境變數，例如 `MDREP_UI_ALLOW_LEGACY_GET_READS=1`，預設關閉。
- `GET /api/export/download` 不納入退場，因為瀏覽器下載需要可導向 URL。

## 不包含項目
- 不移除 CLI 抓數指令。
- 不改 `GET /api/export/download`。
- 不重新調整前端 UI 或頁面設計，除非測試發現仍依賴 legacy GET。
- 不 deploy、不 push，除非 PM 另行要求。

## 建議驗證指令
```bash
pnpm -C frontend build
pnpm -C frontend test:controller-guard
.venv/bin/python -m pytest tests/test_link_policy.py
.venv/bin/python -m pytest tests/test_ui_shell.py -k 'status or frame or media_demand or legacy_get or export_download'
git diff --check
```

## 成功標準
- 前端與文件仍無舊式 long query URL。
- `POST /api/status`、`POST /api/frame`、`POST /api/ssp/media-demand` 正常。
- `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand` 的預設行為已符合退場策略。
- `GET /api/export/download` 仍可下載。
- 測試清楚覆蓋退場行為與下載例外。

## 失敗條件 / blocker
- 任一前端 workflow 還依賴 legacy GET read endpoint。
- 退場誤傷 export download。
- 文件仍教使用 GET query 呼叫 runtime read APIs。

## 證據路徑
- `<repo-root>/.work/CARD-MDREPORT-LEGACY-GET-RETIRE-20260626/evidence/`
