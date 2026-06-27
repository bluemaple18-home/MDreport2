# Status

## 目前狀態
implementation_passed

## Root Question
後端 `GET /api/status`、`GET /api/frame`、`GET /api/ssp/media-demand` legacy read endpoints 是否也應預設拒絕，讓 POST-only read API policy 完整閉環？

## Blocker
無。

## Fork
- 已採保守退場：三個 GET read endpoints 預設回 `405 Method Not Allowed`。
- 短期相容旗標保留：`MDREP_UI_ALLOW_LEGACY_GET_READS=1`。
- 後續可選 fork：另開卡完全移除 legacy GET handler 與相容旗標。

## 目前狀態
上一張 link policy / external API gate 卡已 review passed；本卡後端 legacy GET read endpoints 收斂已完成並通過驗證。

## 下一步
等待 PM 決定是否 commit / PR / deploy；若政策要完全移除相容旗標，另開移除相容層卡。

## 等待條件
等待是否提交、發 PR 或部署的決策。

## 限制
- 不要移除 CLI 抓數能力。
- 不要改掉 `GET /api/export/download`。
- 不要把本地絕對路徑寫入可複製命令。
