# MDreport Bot Count Inventory

Paths below are repo-relative. `runtime repo` refers to the currently installed MDreport runtime worktree; `legacy repo` refers to the older card/source repo.

## True Runners / Owner Bots

| Candidate | Count As Owner Bot | Boundary | Evidence |
| --- | --- | --- | --- |
| `mdreport-ui-shell` | yes | launchd `RunAtLoad`, `KeepAlive`, HTTP runtime API, frontend static host, logs, sandbox action locks | `deploy/com.mattkuo.mdreport.ui-shell.plist`; `app/ui_shell.py`; `logs/ui_shell.out.log`; `logs/ui_shell.err.log` |
| `mdreport-daily-fetch` | yes | launchd schedule, lock dir, task file, run log, latest log, exit status, DSP / SSP / SSP ad group fetch orchestration | `deploy/com.mattkuo.mdreport.daily-fetch.plist`; `scripts/fetch_previous_day.sh`; `logs/daily_fetch/latest.log` |

### `mdreport-ui-shell`

- Entry command: `app/ui_shell.py --host 0.0.0.0 --port 8510`.
- Runtime API: `/api/status`, `/api/frame`, `/api/ssp/media-demand`, `/api/export/download`, `/api/action`.
- Failure / state boundary:
  - launchd service label `com.mattkuo.mdreport.ui-shell`
  - `KeepAlive=true`
  - `logs/ui_shell.out.log`
  - `logs/ui_shell.err.log`
  - sandbox mutating action lock in `app/ui_shell.py`
- Normalized status source:
  - `/api/status`
  - SQLite `run_log`, `audit_log`, `publish_runs`, `evidence_index`

### `mdreport-daily-fetch`

- Entry command: `scripts/fetch_previous_day.sh`.
- Schedule: `StartCalendarInterval` at 00:30 plus `RunAtLoad=true`.
- Failure / state boundary:
  - launchd service label `com.mattkuo.mdreport.daily-fetch`
  - lock directory `${TMPDIR:-/tmp}/mdreport_daily_fetch.lock`
  - `logs/daily_fetch/tasks_<stamp>.tsv`
  - `logs/daily_fetch/daily_fetch_<stamp>.log`
  - `logs/daily_fetch/latest.log`
  - final `status=0/1`
- Runtime calls:
  - `app/main.py --root <repo-root> fetch-dsp-api --date <date>`
  - `app/main.py --root <repo-root> fetch-ssp-api --date <date>`
  - `app/main.py --root <repo-root> fetch-ssp-ad-group-api --date <date>`
  - `scripts/sync_frontend_runtime_db.py --root <repo-root> --sandbox ...`
- Latest observed evidence:
  - `logs/daily_fetch/latest.log` records DSP and SSP fetch for 2026-06-22, SSP ad group fetch, sandbox DB copies, and final `status=0`.

## Gates

| Candidate | Count As Owner Bot | Why |
| --- | --- | --- |
| `bootstrap` | no | CLI health/setup action, not a resident runner |
| `health` | no | validation gate, exposed through CLI and `/api/status` |
| `strict_acceptance_gate` | no | contract enforcement inside runtime bootstrap/service flow |
| `Evidence / Acceptance Summary` | no owner bot; yes formal card | normalized team status can be built from runtime health, run logs, audit logs, publish runs, evidence index, and daily fetch logs |

Evidence:

- `README.md` lists bootstrap/health commands and the strict acceptance gate as runtime foundation.
- `app/main.py` exposes `bootstrap`, `health`, fetch, save, modify, and export commands.
- `app/ui_shell.py` collects health and recent status rows from SQLite.

## Tools / Harnesses

| Candidate | Classification | Evidence |
| --- | --- | --- |
| `app/main.py` | CLI / harness | Exposes bootstrap, health, seed, fetch, monthly, save, modify, export commands |
| `scripts/codegraph_sync_on_change.sh` | infra sidecar / tool | Uses CodeGraph binary, state file, lock dir, source signature, and sync log |
| `com.mattkuo.mdreport.codegraph-sync` | launchd sidecar / tool | `deploy/com.mattkuo.mdreport.codegraph-sync.plist` uses `StartInterval=30`, but owns code index freshness rather than business runtime |
| smoke / service scripts | operator tools | `scripts/smoke_bootstrap.sh`, `scripts/service_ops.sh`, `scripts/start_lan.sh`, install scripts |

## Visual-Only / Workflow Surfaces

These should not be counted as owner bots:

- DSP workflow
- SSP workflow
- Monthly workflow
- Overview workspace
- Rawdata workspace
- Pivot workspace
- Result workspace
- DSP Tab4 delivery view
- SSP media demand workspace
- SSP ad group monitor workspace
- SSP padding parity workspace
- Monthly P4 and monthly charts workspaces

Reason: they are front-end views or workflow modes inside the `mdreport-ui-shell` runner. They do not have separate launchd labels, independent process lifetime, independent locks, or standalone failure/artifact boundaries.

## Legacy / Stale Candidates

| Candidate | Classification | Reason |
| --- | --- | --- |
| legacy Streamlit `md_app.py` service | legacy runner candidate, not current Office owner | legacy repo has old launchd plist and logs, but current installed user LaunchAgents point to the newer `app/ui_shell.py` runtime |
| legacy `fetch_daily.py` | legacy runner candidate | old SSP SQLite fetch script; current daily fetch uses `scripts/fetch_previous_day.sh` in the newer runtime |
| legacy `fetch_dsp_daily.py` | legacy runner candidate | old DSP-specific schedule; current daily fetch groups DSP / SSP / SSP ad group under one daily pipeline |
| old `Record Validator` visual seat | visual-only / stale | prior ai-core architecture doc marked it as visual seat; current discovery should not promote it to owner bot |

## Recommended Office Mapping

| Office Item | Type | Counted In |
| --- | --- | --- |
| `mdreport-ui-shell` | owner bot / true runner | owner_bot_count, true_runner_count, formal_agent_count |
| `mdreport-daily-fetch` | owner bot / true runner | owner_bot_count, true_runner_count, formal_agent_count |
| `Runtime Contract / CLI Harness` | formal tool card | formal_agent_count |
| `Evidence / Acceptance Summary` | formal gate/status card | formal_agent_count |
| `codegraph-sync` | infra tool | tools only |
| UI tabs/workspaces | visual surfaces | visual_only only |

Final recommendation:

- `owner_bot_count`: 2
- `true_runner_count`: 2
- `formal_agent_count`: 4
