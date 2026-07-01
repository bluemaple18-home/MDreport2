#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import plistlib
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from infra.sqlite.bootstrap import bootstrap_health, build_config, resolve_manifest_rel

SUMMARY_REL = Path(".work/office_hub/external/mdreport/summary.json")
UI_LABEL = "com.mattkuo.mdreport.ui-shell"
DAILY_FETCH_LABEL = "com.mattkuo.mdreport.daily-fetch"
CODEGRAPH_LABEL = "com.mattkuo.mdreport.codegraph-sync"

LaunchctlReader = Callable[[str], dict[str, Any]]
HealthReader = Callable[[Path, str | None, str | None], dict[str, Any]]


def repo_rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return ""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_launchctl_output(output: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for raw_line in output.splitlines():
        line = raw_line.strip().rstrip(";")
        match = re.match(r'"?([^"=]+)"?\s*=\s*(.+)$', line)
        if not match:
            continue
        key = match.group(1).strip()
        raw_value = match.group(2).strip().strip('"')
        if raw_value in {"true", "false"}:
            value: Any = raw_value == "true"
        else:
            try:
                value = int(raw_value)
            except ValueError:
                value = raw_value
        fields[key] = value
    return fields


def read_launchctl_status(label: str) -> dict[str, Any]:
    try:
        result = subprocess.run(
            ["launchctl", "list", label],
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        return {
            "label": label,
            "loaded": None,
            "running": None,
            "pid": None,
            "last_exit_status": None,
            "query_status": "launchctl_unavailable",
        }

    if result.returncode != 0:
        return {
            "label": label,
            "loaded": False,
            "running": False,
            "pid": None,
            "last_exit_status": None,
            "query_status": "not_loaded",
        }

    parsed = parse_launchctl_output(result.stdout)
    pid = parsed.get("PID")
    last_exit = parsed.get("LastExitStatus")
    return {
        "label": label,
        "loaded": True,
        "running": isinstance(pid, int) and pid > 0,
        "pid": pid if isinstance(pid, int) else None,
        "last_exit_status": last_exit if isinstance(last_exit, int) else None,
        "query_status": "ok",
    }


def read_plist_summary(root: Path, rel_path: str) -> dict[str, Any]:
    path = root / rel_path
    summary: dict[str, Any] = {"path": rel_path, "exists": path.exists()}
    if not path.exists():
        return summary
    try:
        with path.open("rb") as fh:
            data = plistlib.load(fh)
    except Exception as exc:
        summary["parse_error"] = type(exc).__name__
        return summary

    program_args = data.get("ProgramArguments")
    schedule = data.get("StartCalendarInterval")
    summary["label"] = data.get("Label", "")
    summary["run_at_load"] = bool(data.get("RunAtLoad", False))
    summary["keep_alive"] = bool(data.get("KeepAlive", False))
    summary["program_arguments"] = program_args if isinstance(program_args, list) else []
    summary["schedule"] = schedule if isinstance(schedule, dict) else {}
    return summary


def collect_runtime_health(root: Path, env: str | None, manifest: str | None) -> dict[str, Any]:
    try:
        manifest_rel = resolve_manifest_rel(manifest, env)
        cfg = build_config(root, manifest_rel, env)
        health = bootstrap_health(root, cfg.manifest_rel, cfg.runtime_env)
        return {
            "status": health.get("status", "unknown") if isinstance(health, dict) else "unknown",
            "runtime_env": cfg.runtime_env,
            "manifest": cfg.manifest_rel,
            "db_path": repo_rel(root, cfg.db_path),
            "artifact_root": repo_rel(root, cfg.artifact_root),
            "reason_code": health.get("reason_code", "") if isinstance(health, dict) else "",
        }
    except Exception as exc:
        return {
            "status": "fail",
            "runtime_env": str(env or "prod"),
            "manifest": str(manifest or ""),
            "db_path": "",
            "artifact_root": "",
            "reason_code": type(exc).__name__,
        }


def read_text_tail(path: Path, *, limit: int = 40) -> list[str]:
    if not path.exists() or not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-limit:]


def read_text_lines(path: Path) -> list[str]:
    if not path.exists() or not path.is_file():
        return []
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def parse_daily_fetch_log(root: Path) -> dict[str, Any]:
    rel = "logs/daily_fetch/latest.log"
    path = root / rel
    lines = read_text_lines(path)
    out: dict[str, Any] = {
        "path": rel,
        "exists": path.exists(),
        "status": "unknown",
        "end_date": "",
        "runtime_env": "",
        "task_count": None,
    }
    for line in lines:
        if line.startswith("status="):
            out["status"] = "ok" if line.strip() == "status=0" else "fail"
        elif line.startswith("end_date="):
            out["end_date"] = line.split("=", 1)[1].strip()
        elif line.startswith("runtime_env="):
            out["runtime_env"] = line.split("=", 1)[1].strip()
        elif line.startswith("task_count="):
            raw = line.split("=", 1)[1].strip()
            try:
                out["task_count"] = int(raw)
            except ValueError:
                out["task_count"] = None
    return out


def collect_ui_evidence_refs(root: Path) -> list[dict[str, str]]:
    candidates: list[Path] = []
    evidence_roots = [
        root / "artifacts" / "evidence",
        root / ".work",
        root / ".ai",
    ]
    name_re = re.compile(r"(ui|frontend|browser|acceptance|screenshot|screen|visual)", re.IGNORECASE)
    for evidence_root in evidence_roots:
        if not evidence_root.exists():
            continue
        for path in evidence_root.rglob("*"):
            if not path.is_file():
                continue
            rel = repo_rel(root, path)
            if not rel:
                continue
            if name_re.search(rel):
                candidates.append(path)

    candidates.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    refs: list[dict[str, str]] = []
    for path in candidates[:12]:
        refs.append(
            {
                "path": repo_rel(root, path),
                "kind": "browser_ui_acceptance",
                "updated_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z"),
            }
        )
    return refs


def derive_ui_status(
    *,
    launchd: dict[str, Any],
    health: dict[str, Any],
    evidence_refs: list[dict[str, str]],
) -> tuple[str, str]:
    if launchd.get("loaded") is False:
        return "fail", "launchd_not_loaded"
    if launchd.get("last_exit_status") not in {None, 0}:
        return "fail", "launchd_last_exit_nonzero"
    if health.get("status") != "ok":
        return "fail", "runtime_health_not_ok"
    if not evidence_refs:
        return "warn", "missing_browser_ui_acceptance_evidence"
    if launchd.get("running") is True:
        return "ok", "running_health_ok_with_evidence"
    return "warn", "launchd_running_state_unknown_or_stopped"


def derive_daily_fetch_status(*, launchd: dict[str, Any], log_summary: dict[str, Any]) -> tuple[str, str]:
    if launchd.get("loaded") is False:
        return "fail", "launchd_not_loaded"
    if launchd.get("last_exit_status") not in {None, 0}:
        return "fail", "launchd_last_exit_nonzero"
    if log_summary.get("status") == "fail":
        return "fail", "latest_log_status_fail"
    if launchd.get("loaded") is True and log_summary.get("status") == "ok":
        return "ok", "launchd_loaded_latest_log_ok"
    if launchd.get("loaded") is True:
        return "warn", "launchd_loaded_latest_log_missing_or_unknown"
    return "warn", "launchd_state_unknown"


def rollup_status(statuses: list[str]) -> str:
    if any(status == "fail" for status in statuses):
        return "fail"
    if any(status == "warn" for status in statuses):
        return "warn"
    if all(status == "ok" for status in statuses):
        return "ok"
    return "unknown"


def build_summary(
    *,
    root: Path,
    env: str | None = None,
    manifest: str | None = None,
    generated_at: str | None = None,
    launchctl_reader: LaunchctlReader = read_launchctl_status,
    health_reader: HealthReader = collect_runtime_health,
) -> dict[str, Any]:
    root = root.resolve()
    ui_launchd = launchctl_reader(UI_LABEL)
    daily_launchd = launchctl_reader(DAILY_FETCH_LABEL)
    codegraph_launchd = launchctl_reader(CODEGRAPH_LABEL)
    runtime_health = health_reader(root, env, manifest)
    ui_evidence_refs = collect_ui_evidence_refs(root)
    daily_log = parse_daily_fetch_log(root)
    ui_status, ui_reason = derive_ui_status(
        launchd=ui_launchd,
        health=runtime_health,
        evidence_refs=ui_evidence_refs,
    )
    daily_status, daily_reason = derive_daily_fetch_status(
        launchd=daily_launchd,
        log_summary=daily_log,
    )

    return {
        "schema_version": "mdreport.loop_runner_control.v1",
        "generated_at": generated_at or utc_now(),
        "project": {
            "id": "mdreport",
            "owner": "external:mdreport",
            "repo_root": "external:mdreport",
        },
        "status": rollup_status([ui_status, daily_status]),
        "ui_shell": {
            "status": ui_status,
            "reason": ui_reason,
            "service": ui_launchd,
            "plist": read_plist_summary(root, "deploy/com.mattkuo.mdreport.ui-shell.plist"),
            "runtime_health": runtime_health,
            "url": "http://127.0.0.1:8510/",
            "logs": {
                "stdout": "logs/ui_shell.out.log",
                "stderr": "logs/ui_shell.err.log",
            },
            "browser_acceptance_evidence_refs": ui_evidence_refs,
            "evidence_required_for_ok": True,
        },
        "daily_fetch": {
            "status": daily_status,
            "reason": daily_reason,
            "service": daily_launchd,
            "plist": read_plist_summary(root, "deploy/com.mattkuo.mdreport.daily-fetch.plist"),
            "latest_log": daily_log,
        },
        "runner_control": {
            "mode": "read_only",
            "mutations_allowed": False,
            "operation_card_required_for_mutation": True,
            "observed_labels": [
                UI_LABEL,
                DAILY_FETCH_LABEL,
                CODEGRAPH_LABEL,
            ],
            "codegraph_sync": {
                "service": codegraph_launchd,
                "plist": read_plist_summary(root, "deploy/com.mattkuo.mdreport.codegraph-sync.plist"),
            },
        },
        "inputs": {
            "ownership_matrix": "docs/loop_ownership_matrix.md",
            "team_config": "config/teams/mdreport.yaml",
        },
    }


def write_summary(summary: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export read-only MDreport loop runner status summary")
    parser.add_argument("--root", default=str(ROOT_DIR))
    parser.add_argument("--output", default=str(SUMMARY_REL))
    parser.add_argument("--env", choices=["prod", "test"], default=None)
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--print", action="store_true", dest="print_json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    summary = build_summary(root=root, env=args.env, manifest=args.manifest)
    write_summary(summary, output)
    if args.print_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] in {"ok", "warn"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
