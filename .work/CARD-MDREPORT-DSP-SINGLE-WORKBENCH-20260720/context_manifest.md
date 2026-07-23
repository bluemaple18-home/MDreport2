---
id: CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720-context
status: active
type: context_manifest
---

# Context Manifest

## Task Type

- frontend / acceptance

## Must Read

- `frontend/src/shell/WorkbenchCommandDeck.tsx`
- `frontend/src/shell/MainWorkspaceRenderer.tsx`
- `frontend/src/components/workspaces/tab4.tsx`
- `frontend/src/components/workspaces/dspOrderAttribution.tsx`
- `frontend/src/state/runtimeContract.ts`
- `frontend/src/shell/useAppShellController.ts`
- `tests/test_dsp_order_attribution.py`

## Do Not Touch

- Performance Hub、Monthly、SSP 與其他 `.work` 卡片。
- 正式資料與 deployment 狀態。

## Evidence First

- true

## Workspace

- `.work/CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720/`

## Next Step

- 實作 S1：DSP 單一入口。
