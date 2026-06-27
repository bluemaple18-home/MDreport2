# Context Manifest

## 上游卡片
- `.work/CARD-MDREPORT-LINK-POLICY-REVIEW-20260626/`
- `.work/CARD-MDREPORT-LINK-POLICY-REVIEW-20260626/evidence/review_result.md`

## 主要檔案
- `app/ui_shell.py`
- `frontend/src/api/runtimeApi.ts`
- `tests/test_link_policy.py`
- `tests/test_ui_shell.py`
- `README.md`
- `docs/RELEASE_SOP.md`

## 已知事實
- 前端 source/dist 已不使用 `GET /api/status?...`、`GET /api/frame?...`、`GET /api/ssp/media-demand?...`。
- POST read APIs 已可用。
- `GET /api/export/download` 是下載例外，應保留。
- 後端目前仍保留 legacy GET read handlers，作舊工具相容。

## 建議新增測試
- GET `/api/status` 預設拒絕。
- GET `/api/frame` 預設拒絕。
- GET `/api/ssp/media-demand` 預設拒絕。
- POST 三個 read APIs 仍通過。
- GET `/api/export/download` 仍通過。
- 如果採 allow flag，補 flag 開啟時 legacy GET 可用的短期相容測試。
