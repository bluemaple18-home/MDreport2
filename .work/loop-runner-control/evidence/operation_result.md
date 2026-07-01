# CARD-MDREPORT-DAILY-FETCH-RERUN-VERIFY Result

## Root Question

Can MDreport daily-fetch recover from the previous runner failure and produce an office hub summary with separated UI shell and daily fetch status?

## Evidence

- `bash -n scripts/fetch_previous_day.sh`: pass.
- Focused tests: `.venv/bin/python -m unittest tests.test_loop_runner_control_exporter tests.test_daily_fetch_script -v`: 6 tests OK.
- Manual controlled rerun with `MDREP_DAILY_FETCH_END_DATE=2026-06-30` and `MDREP_DAILY_FETCH_START_DATE=2026-06-30`: exit 0 after network access was allowed.
- Launchd kickstart: `launchctl kickstart gui/501/com.mattkuo.mdreport.daily-fetch`: completed; `launchctl list com.mattkuo.mdreport.daily-fetch` reported `LastExitStatus = 0`.
- Latest daily fetch log: `logs/daily_fetch/latest.log` ends with `status=0`.
- Exported summary: `.work/office_hub/external/mdreport/summary.json` reports top-level `status=ok`, `ui_shell.status=ok`, and `daily_fetch.status=ok`.

## Interpretation

The earlier `sandbox_args[@]: unbound variable` failure was stale launchd history from an older run. The current `scripts/fetch_previous_day.sh` path completed through SSP ad-group fetch, month-end monthly fetch, media cost analysis, dimension summary, and frontend runtime DB sync.

## Remaining Risk

- `runner_control.codegraph_sync.service.last_exit_status` is still `256`; this card only required UI shell and daily fetch separation, so it is retained as observed state and not folded into the top-level status.
- The full test suite still has unrelated pre-existing CLI/UI/browser failures; focused tests for this card pass.
