# CARD-MDREPORT-BOT-COUNT-DISCOVERY-20260624 Result

## Current State

MDreport Team should be represented as **2 owner bots / true runners** in Agent Office Hub:

1. `mdreport-ui-shell`：常駐 runtime API + frontend static host。
2. `mdreport-daily-fetch`：每日缺漏偵測與 DSP / SSP / SSP ad group 補抓管線。

Recommended counts:

```text
MDreport Team
- project_team: true
- bot_count_status: known
- recommended_owner_bot_count: 2
- recommended_true_runner_count: 2
- recommended_formal_agent_count: 4
- true_runners:
  - mdreport-ui-shell
  - mdreport-daily-fetch
- gates:
  - bootstrap / health acceptance gate
  - strict acceptance gate
  - runtime status / evidence summary
- tools:
  - app/main.py CLI
  - codegraph-sync sidecar
  - smoke / bootstrap / service ops scripts
- visual_only:
  - DSP / SSP / Monthly workflow tabs
  - Overview / Rawdata / Pivot / Result workspaces
  - DSP Tab4, SSP media demand, SSP ad group monitor, monthly P4/charts surfaces
- runtime_flows:
  - deploy/com.mattkuo.mdreport.ui-shell.plist -> app/ui_shell.py --host 0.0.0.0 --port 8510
  - deploy/com.mattkuo.mdreport.daily-fetch.plist -> scripts/fetch_previous_day.sh
  - app/main.py CLI commands for manual harness calls
- status_sources:
  - /api/status from app/ui_shell.py
  - SQLite run_log / audit_log / publish_runs / evidence_index
  - logs/daily_fetch/latest.log
  - launchd labels com.mattkuo.mdreport.ui-shell and com.mattkuo.mdreport.daily-fetch
- next_action: update ai-core config/teams/mdreport.yaml from unknown to known using evidence/recommended_office_summary.json
```

## Mismatch / Breakpoints

- The old Office snapshot that suggested 3 visual seats should not be reused as bot count truth. `ai-core/docs/local-robot-architecture-v1.md` calls one MDreport seat a `visual seat`, while `ai-core/config/teams/mdreport.yaml` still marks MDreport bot count as `unknown`.
- The legacy MDreport repo still contains older launchd plist names and Streamlit-era scripts, but the currently installed user LaunchAgents point to the newer runtime worktree and its `app/ui_shell.py` / `scripts/fetch_previous_day.sh` flow.
- `codegraph-sync` is a scheduled sidecar and should stay under tools / infra. It has a launchd label, but its responsibility is keeping CodeGraph fresh, not owning MDreport business runtime.
- UI tabs and frontend workspaces are workflow surfaces. They do not have independent process, schedule, lock, retry, timeout, artifact, or failure boundaries.

## Formal Cards

Keep **4 formal Team board cards / workflow steps**:

1. `Runtime UI Shell`：owner bot, API + frontend static host, exposes `/api/status`, `/api/frame`, `/api/action`.
2. `Daily Data Fetch`：owner bot, launchd schedule, missing-day detection, DSP / SSP / SSP ad group fetch, sandbox DB sync.
3. `Runtime Contract / CLI Harness`：formal tool card for `app/main.py` commands such as bootstrap, health, fetch, save, modify, export.
4. `Evidence / Acceptance Summary`：formal gate card over health checks, run logs, audit logs, publish runs, evidence index, and daily fetch logs.

## Evidence Summary

- `deploy/com.mattkuo.mdreport.ui-shell.plist` defines `com.mattkuo.mdreport.ui-shell`, runs `app/ui_shell.py`, has `RunAtLoad=true`, `KeepAlive=true`, and writes `logs/ui_shell.*.log`.
- `deploy/com.mattkuo.mdreport.daily-fetch.plist` defines `com.mattkuo.mdreport.daily-fetch`, runs `scripts/fetch_previous_day.sh`, has `StartCalendarInterval 00:30`, `RunAtLoad=true`, and writes `logs/daily_fetch/launchd.*.log`.
- `scripts/fetch_previous_day.sh` owns a lock directory, task file, per-run log, `latest.log`, missing-date detection, DSP / SSP / SSP ad group fetch calls, and final status.
- `logs/daily_fetch/latest.log` shows a successful run for 2026-06-22 data with `status=0`, including DSP, SSP, SSP ad group fetch, and frontend sandbox DB sync.
- `app/ui_shell.py` exposes mutating actions but protects sandbox actions with a per-sandbox lock, and `/api/status` normalizes health plus recent `run_log`, `audit_log`, `publish_runs`, and `evidence_index`.
- `README.md` names the system as one runtime with DSP, SSP, Monthly, runtime foundation, evidence, sandbox, and frontend workbench capabilities. These are capabilities inside the two-runner runtime, not separate bots.

## Residual Risk

- This card did not install, restart, or mutate services by design.
- Process inspection via `pgrep` was unavailable in this sandbox, so live process evidence relies on `launchctl list <label>` and logs.
- The card source lives in the legacy repo, while current runtime launchd labels point to the newer runtime worktree. The recommendation intentionally follows current installed runtime and current repo contracts rather than old snapshot labels.
