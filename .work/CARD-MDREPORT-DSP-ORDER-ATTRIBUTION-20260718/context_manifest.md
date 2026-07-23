---
id: CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718-context
status: in_progress
type: context_manifest
---

# Context Manifest

## 必讀

- `README.md`
- `infra/sqlite/repository.py`
- `domain/services.py`
- `app/ui_shell.py`
- `frontend/src/components/workspaces/tab4.tsx`
- `frontend/src/components/workspaces/rawdata.tsx`
- `frontend/src/components/workspaces/pivot.tsx`
- `frontend/src/shell/useAppShellController.ts`
- `frontend/src/state/useRuntimeStore.ts`
- `frontend/src/types.ts`
- `tests/test_ui_shell.py`

## 現況事實

- DSP `訂單` 由 API `campaign_id` 正規化而來。
- Pivot 已優先使用 `最終經銷商` 聚合。
- Tab4 目前是唯讀預覽與 export，沒有訂單歸屬編修契約。
- Rawdata 目前存在一般 inline edit；本卡不得讓金額成為 Tab4 可編欄位。
- worktree 已有其他未提交變更；不得觸碰 `.work/current/`、Performance Hub、monthly builder 與其測試。

## Evidence First

- task_type: frontend / implementation
- evidence_first: true
- browser protocol: `~/ai-core/rules/11-browser-verification-protocol.md`
- workspace: `.work/CARD-MDREPORT-DSP-ORDER-ATTRIBUTION-20260718/`
