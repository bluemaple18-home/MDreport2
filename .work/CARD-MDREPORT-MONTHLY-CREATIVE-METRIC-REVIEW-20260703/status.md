# Status

## root question
月報簡報素材「創意型流量池」是否已改成統一聚合表，由後端明確輸出 `trafficMetrics` / `performanceMetrics`，並讓前端依 metric family 取值？

## 目前狀態
待 review。

## 已知變更範圍
- `domain/services.py`：`trafficDaily.creative` 新增 `trafficMetrics`、`performanceMetrics`、`metricSources`，保留頂層欄位作相容。
- `frontend/src/types.ts`：新增 `MonthlyChartMetricFamily` 與 metric family 型別。
- `frontend/src/components/workspaces/monthlyCharts.tsx`：Req / Imps / Fillrate 讀 traffic family；CPC / CTR 讀 performance family。
- `tests/test_phase2_services.py`：新增回歸斷言。

## 等待條件
Reviewer 檢查 correctness、regression、schema contract 與測試覆蓋。

## 限制
不要擴大到重做整個 monthly chart snapshot schema；本卡只審查創意型流量池 metric family 修正。
