# Result

## 結論
Legacy GET read endpoints 已完成保守退場，驗證通過。

## 已完成
- `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand` 預設回 `405 Method Not Allowed`。
- 預設拒絕回應包含 `error_code=LEGACY_GET_READS_DISABLED` 與 `Allow: POST`。
- 短期相容入口保留在明確環境變數 `MDREP_UI_ALLOW_LEGACY_GET_READS=1` 下。
- `POST /api/status`、`POST /api/frame`、`POST /api/ssp/media-demand` 正常保留。
- `GET /api/export/download` 未納入退場，下載例外仍通過測試。
- README 與 release SOP 已同步 POST-only read API policy。

## 證據
- `.work/CARD-MDREPORT-LEGACY-GET-RETIRE-20260626/evidence/implementation_result.md`

## 剩餘風險
- legacy GET 相容旗標仍可由 operator 明確開啟；這是本卡採用的保守退場策略。若要完全移除 legacy GET handler，需要下一張卡移除 flag path。
