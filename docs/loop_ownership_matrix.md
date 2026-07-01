# MDreport Loop Ownership Matrix

本文件只定義 loop / runner 的唯讀觀測邊界。啟停、reload、部署與排程變更必須走獨立人工核准操作卡，不屬於 loop runner control exporter。

| Loop | Owner | Launchd label | Runtime source | Summary section | Mutation boundary |
| --- | --- | --- | --- | --- | --- |
| UI shell | external:mdreport | `com.mattkuo.mdreport.ui-shell` | `deploy/com.mattkuo.mdreport.ui-shell.plist`, `logs/ui_shell.out.log`, `logs/ui_shell.err.log`, runtime health | `ui_shell` | Read-only status only |
| Daily fetch | external:mdreport | `com.mattkuo.mdreport.daily-fetch` | `deploy/com.mattkuo.mdreport.daily-fetch.plist`, `logs/daily_fetch/latest.log` | `daily_fetch` | Read-only status only |
| CodeGraph sync | external:mdreport | `com.mattkuo.mdreport.codegraph-sync` | `deploy/com.mattkuo.mdreport.codegraph-sync.plist` | `runner_control.observed_labels` | Read-only status only |

## Export Contract

- Primary artifact: `.work/office_hub/external/mdreport/summary.json`
- Artifact owner: `external:mdreport`
- Exporter entrypoint: `scripts/export_loop_runner_control_summary.py`
- Paths in the exported contract use repo-relative paths or `external:mdreport`.

## Acceptance Evidence

When `ui_shell.status` is `ok`, `ui_shell.browser_acceptance_evidence_refs` must include at least one repo-relative browser/UI evidence path. If no UI evidence exists, the exporter must report `warn` instead of `ok`.
