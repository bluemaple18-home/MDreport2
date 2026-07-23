from __future__ import annotations

import argparse
import gzip
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from http.cookies import SimpleCookie
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import smtplib
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from domain.services import (
    CanonicalService,
    _resolve_year_month,
)
from infra.sqlite.bootstrap import (
    AcceptanceGateError,
    bootstrap_health,
    bootstrap_init,
    build_config,
    ensure_acceptance_gate,
    get_feature_flags,
    resolve_manifest_rel,
    run_health_check,
)
from infra.sqlite.data_seed import (
    promote_seed_canonical_to_live,
    rebuild_canonical_from_seed,
)
from infra.sqlite.repository import SQLiteRepository

FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"
SANDBOX_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SANDBOX_BASELINE_ID = "_baseline"
SANDBOX_MUTATING_ACTIONS = {
    "save",
    "modify",
    "export",
    "tab4_delivery",
    "dsp_order_attribution_confirm",
    "ssp_media_save",
    "monthly_p4_save",
    "monthly_p4_test_save",
    "monthly_p4_test_template_upload",
    "monthly_p4_close",
    "fetch_ssp_api",
    "fetch_ssp_excluding_padding_api",
    "fetch_ssp_ad_group_api",
    "fetch_dsp_api",
    "seed_rebuild",
    "seed_promote_live",
    "sandbox_reset",
}
EXTERNAL_FETCH_ACTIONS = {
    "fetch_ssp_api",
    "fetch_ssp_excluding_padding_api",
    "fetch_ssp_ad_group_api",
    "fetch_dsp_api",
}
LEGACY_GET_READS_ENV = "MDREP_UI_ALLOW_LEGACY_GET_READS"
EXTERNAL_AUTH_ENABLED_ENV = "MDREP_EXTERNAL_AUTH_ENABLED"
EXTERNAL_AUTH_ALLOWED_DOMAINS_ENV = "MDREP_EXTERNAL_AUTH_ALLOWED_DOMAINS"
EXTERNAL_AUTH_SECRET_ENV = "MDREP_EXTERNAL_AUTH_SECRET"
EXTERNAL_AUTH_COOKIE = "mdrep_external_auth"
EXTERNAL_AUTH_DEFAULT_DOMAIN = "clickforce.com.tw"
EXTERNAL_AUTH_CODE_TTL_SECONDS = 600
EXTERNAL_AUTH_SESSION_TTL_SECONDS = 8 * 60 * 60
EXTERNAL_AUTH_MAX_ATTEMPTS = 5
JSON_GZIP_MIN_BYTES = 1024
_SANDBOX_LOCKS: dict[str, threading.Lock] = {}
_SANDBOX_LOCKS_GUARD = threading.Lock()
_EXTERNAL_AUTH_LOCK = threading.Lock()
_EXTERNAL_AUTH_CODES: dict[str, dict[str, Any]] = {}
_EXTERNAL_AUTH_SESSIONS: dict[str, dict[str, Any]] = {}


class SandboxBusyError(RuntimeError):
    pass


@dataclass(frozen=True)
class UiContext:
    root: Path
    runtime_env: str
    manifest_rel: str
    workflow: str
    template_version: str
    rule_version: str
    artifact_root: Path
    db_path: Path | None = None
    monthly_p4_test_db_path: Path | None = None
    sandbox_id: str = ""
    sandbox_baseline_db_path: Path | None = None


def _read_recent_rows(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    cols = [str(c[0]) for c in cur.description]
    out: list[dict[str, Any]] = []
    for row in cur.fetchall():
        out.append({cols[idx]: row[idx] for idx in range(len(cols))})
    return out


def _build_service(
    root: Path,
    manifest_rel: str,
    runtime_env: str | None = None,
    *,
    db_path: Path | None = None,
    monthly_p4_test_db_path: Path | None = None,
) -> CanonicalService:
    ensure_acceptance_gate(root, manifest_rel, runtime_env)
    cfg = build_config(root, manifest_rel, runtime_env)
    feature_flags = get_feature_flags(root, manifest_rel, runtime_env)
    effective_db_path = db_path or cfg.db_path
    repo = SQLiteRepository(effective_db_path, project_root=root)
    test_db_path = monthly_p4_test_db_path or _resolve_monthly_p4_test_db_path(effective_db_path)
    _ensure_sqlite_file(test_db_path)
    monthly_test_repo = SQLiteRepository(test_db_path, project_root=root)
    return CanonicalService(repo, feature_flags=feature_flags, monthly_test_repo=monthly_test_repo)


def _normalize_sandbox_id(raw: object) -> str:
    sandbox_id = str(raw or "").strip()
    if not sandbox_id:
        return ""
    if not SANDBOX_ID_RE.match(sandbox_id):
        raise ValueError("sandbox 僅允許英數、底線、連字號、點，長度最多 64")
    return sandbox_id


def _ensure_sandbox_feature_enabled(feature_flags: dict[str, bool]) -> None:
    if not feature_flags.get("enable_test_hooks", False):
        raise PermissionError("sandbox disabled: enable_test_hooks required")


def _filter_rows_by_date_range(
    rows: list[dict[str, Any]],
    *,
    start_day: str | None,
    end_day: str | None,
) -> list[dict[str, Any]]:
    start = str(start_day or "").strip()
    end = str(end_day or "").strip()
    if not start or not end:
        return rows
    filtered: list[dict[str, Any]] = []
    for row in rows:
        day = str(row.get("date") or row.get("日期時間") or row.get("日期") or row.get("ts") or "").strip()[:10]
        if start <= day <= end:
            filtered.append(row)
    return filtered


def _row_day_text(row: dict[str, Any]) -> str:
    return str(row.get("date") or row.get("日期時間") or row.get("日期") or row.get("ts") or "").strip()[:10]


def _latest_day_rows(rows: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    latest_day = max((_row_day_text(row) for row in rows if _row_day_text(row)), default="")
    if not latest_day:
        return "", rows
    return latest_day, [row for row in rows if _row_day_text(row) == latest_day]


def _ssp_placement_fact_key(row: dict[str, Any]) -> tuple[str, int, int]:
    try:
        hour = int(row.get("hour") or 0)
    except Exception:
        hour = 0
    try:
        placement_id = int(row.get("placement_id") or 0)
    except Exception:
        placement_id = 0
    return (_row_day_text(row), hour, placement_id)


def _merge_ssp_excluding_padding_rows(
    *,
    including_rows: list[dict[str, Any]],
    excluding_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    excluding_by_key = {_ssp_placement_fact_key(row): row for row in excluding_rows}
    metric_fields = {
        "impression",
        "clicks",
        "revenue",
        "dsp_amount",
        "active_view",
        "active_view_rate",
        "ctr",
        "ecpm",
        "ecpc",
        "invalid_impress",
        "invalid_click",
        "profit",
        "site_mu",
        "advertiser_mu",
        "dsp_ecpm",
        "dsp_ecpc",
    }
    merged: list[dict[str, Any]] = []
    for including in including_rows:
        excluding = excluding_by_key.get(_ssp_placement_fact_key(including), {})
        item = dict(including)
        for field in metric_fields:
            item[field] = excluding.get(field, 0.0)
        item["padding_scope"] = "mixed_request_including_metrics_excluding"
        item["pb"] = 1
        item["request_padding_scope"] = "including_padding"
        item["metric_padding_scope"] = "excluding_padding"
        merged.append(item)
    return merged


def _compact_ssp_anomaly_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sum_fields = {
        "request",
        "impression",
        "clicks",
        "revenue",
        "dsp_amount",
        "active_view",
        "invalid_click",
        "invalid_impress",
        "profit",
        "site_mu",
        "advertiser_mu",
    }
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        date_key = _row_day_text(row)
        supplier = str(row.get("supplier_name") or "未分類供應商").strip() or "未分類供應商"
        site = str(row.get("site_name") or row.get("placement_name") or "未命名網站").strip() or "未命名網站"
        key = (date_key, supplier, site)
        item = grouped.get(key)
        if item is None:
            item = {
                "row_order": len(grouped),
                "source": row.get("source") or "",
                "ts": f"{date_key} 00:00:00" if date_key and date_key != "n/a" else "",
                "date": date_key,
                "hour": 0,
                "placement_id": row.get("placement_id") or 0,
                "placement_name": site,
                "order_id": row.get("order_id") or "",
                "order_name": row.get("order_name") or "",
                "supplier_id": row.get("supplier_id") or 0,
                "supplier_name": supplier,
                "site_id": row.get("site_id") or 0,
                "site_name": site,
                "updated_at": row.get("updated_at") or "",
            }
            for field in sum_fields:
                item[field] = 0.0
            for field in (
                "padding_scope",
                "pb",
                "request_padding_scope",
                "metric_padding_scope",
            ):
                if field in row:
                    item[field] = row.get(field)
            grouped[key] = item
        for field in sum_fields:
            try:
                item[field] = float(item.get(field) or 0.0) + float(row.get(field) or 0.0)
            except Exception:
                item[field] = float(item.get(field) or 0.0)
    return list(grouped.values())


def _sandbox_lock_key(ctx: UiContext) -> str:
    return f"{ctx.root.resolve()}::{ctx.runtime_env}::{ctx.manifest_rel}::{ctx.sandbox_id}"


@contextmanager
def _sandbox_action_lock(ctx: UiContext, action: str):
    if not ctx.sandbox_id or action not in SANDBOX_MUTATING_ACTIONS:
        yield
        return
    key = _sandbox_lock_key(ctx)
    with _SANDBOX_LOCKS_GUARD:
        lock = _SANDBOX_LOCKS.setdefault(key, threading.Lock())
    if not lock.acquire(blocking=False):
        raise SandboxBusyError(f"sandbox busy: {ctx.sandbox_id}")
    try:
        yield
    finally:
        lock.release()


def _copy_sqlite_db(*, source: Path, target: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(f"sandbox baseline DB 不存在: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(source), timeout=30.0) as src:
        src.execute("PRAGMA wal_checkpoint(FULL);")
        with sqlite3.connect(str(target), timeout=30.0) as dst:
            src.backup(dst)


def _ensure_sqlite_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path), timeout=30.0):
        pass


def _resolve_monthly_p4_test_db_path(db_path: Path) -> Path:
    return (db_path.parent / "monthly_p4_test.sqlite").resolve()


def _remove_dir_contents(path: Path) -> int:
    if not path.exists():
        return 0
    removed = 0
    for child in path.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
        removed += 1
    return removed


def _resolve_sandbox_db_path(*, root: Path, db_path: Path, sandbox_id: str) -> Path:
    return (root / "data_sandbox" / sandbox_id / db_path.name).resolve()


def _resolve_sandbox_baseline_db_path(*, root: Path, runtime_env: str, db_path: Path) -> Path:
    return (root / "data_sandbox" / SANDBOX_BASELINE_ID / runtime_env / db_path.name).resolve()


def _resolve_sandbox_artifact_root(*, root: Path, sandbox_id: str) -> Path:
    return (root / "artifacts_sandbox" / sandbox_id).resolve()


def _ensure_sandbox_db(*, baseline_db_path: Path, sandbox_db_path: Path) -> None:
    if sandbox_db_path.exists():
        return
    _copy_sqlite_db(source=baseline_db_path, target=sandbox_db_path)


def _count_baseline_rows(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    with sqlite3.connect(str(db_path), timeout=30.0) as conn:
        total = 0
        canonical_exists = conn.execute(
            "SELECT COUNT(1) FROM sqlite_master WHERE type='table' AND name='canonical_raw'"
        ).fetchone()
        if canonical_exists and int(canonical_exists[0] or 0) > 0:
            row = conn.execute("SELECT COUNT(1) FROM canonical_raw").fetchone()
            total += int(row[0] or 0)
        ssp_exists = conn.execute(
            "SELECT COUNT(1) FROM sqlite_master WHERE type='table' AND name='ssp_raw'"
        ).fetchone()
        if ssp_exists and int(ssp_exists[0] or 0) > 0:
            row = conn.execute("SELECT COUNT(1) FROM ssp_raw").fetchone()
            total += int(row[0] or 0)
        return total


def _prepare_sandbox_baseline_snapshot(
    *,
    root: Path,
    manifest_rel: str,
    runtime_env: str,
    force: bool = False,
) -> dict[str, Any]:
    cfg = build_config(root, manifest_rel, runtime_env)
    if not cfg.db_path.exists():
        raise FileNotFoundError(f"sandbox baseline source DB 不存在: {cfg.db_path}")
    row_count = _count_baseline_rows(cfg.db_path)
    if row_count <= 0:
        raise ValueError("sandbox baseline source DB 沒有資料，拒絕建立空 baseline snapshot")
    snapshot_path = _resolve_sandbox_baseline_db_path(root=root, runtime_env=cfg.runtime_env, db_path=cfg.db_path)
    if snapshot_path.exists() and not force:
        raise FileExistsError(f"sandbox baseline snapshot 已存在，拒絕覆蓋: {snapshot_path}")
    _copy_sqlite_db(source=cfg.db_path, target=snapshot_path)
    return {
        "status": "ok",
        "baseline_db_path": str(snapshot_path),
        "source_db_path": str(cfg.db_path),
        "runtime_env": cfg.runtime_env,
        "row_count": row_count,
        "force": force,
    }


def _sandbox_health(ctx: UiContext) -> dict[str, Any]:
    if not ctx.db_path:
        return {"status": "fail", "reason_code": "SANDBOX_DB_NOT_RESOLVED", "checks": {}}
    cfg = build_config(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    checks: dict[str, Any] = {
        "manifest": ctx.manifest_rel,
        "runtime_env": ctx.runtime_env,
        "db_path": str(ctx.db_path),
        "baseline_db_path": str(ctx.sandbox_baseline_db_path or ""),
        "artifact_root": str(ctx.artifact_root),
        "db_exists": ctx.db_path.exists(),
        "baseline_db_exists": bool(ctx.sandbox_baseline_db_path and ctx.sandbox_baseline_db_path.exists()),
        "sandbox_id": ctx.sandbox_id,
    }
    if not ctx.db_path.exists():
        return {"status": "fail", "reason_code": "SANDBOX_DB_NOT_FOUND", "checks": checks}
    try:
        with sqlite3.connect(str(ctx.db_path), timeout=30.0) as conn:
            run_health_check(conn, cfg.target_version)
            checks["row_count"] = _count_baseline_rows(ctx.db_path)
    except Exception as exc:
        checks["reason"] = str(exc)
        return {"status": "fail", "reason_code": "SANDBOX_HEALTH_CHECK_EXCEPTION", "checks": checks}
    return {"status": "ok", "checks": checks}


def _resolve_artifact_root_within_scope(*, root: Path, artifact_scope_root: Path, artifact_root_raw: object) -> Path:
    scoped_root = artifact_scope_root.resolve()
    if not isinstance(artifact_root_raw, str) or not artifact_root_raw.strip():
        return scoped_root

    candidate = Path(artifact_root_raw.strip())
    resolved = (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    try:
        resolved.relative_to(scoped_root)
    except ValueError as exc:
        raise PermissionError("artifact_root out of allowed artifact scope") from exc
    return resolved


def _resolve_ui_context(
    *,
    root: Path,
    runtime_env_raw: object,
    manifest_raw: object,
    artifact_root_raw: object,
    sandbox_raw: object = "",
    workflow: str,
    template_version: str,
    rule_version: str,
) -> UiContext:
    runtime_env = str(runtime_env_raw or "").strip()
    manifest_rel = resolve_manifest_rel(str(manifest_raw or "").strip() or None, runtime_env or None)
    cfg = build_config(root, manifest_rel, runtime_env or None)
    sandbox_id = _normalize_sandbox_id(sandbox_raw)
    db_path = cfg.db_path
    baseline_db_path: Path | None = None
    artifact_scope_root = cfg.artifact_root
    effective_artifact_root_raw = artifact_root_raw
    if sandbox_id:
        _ensure_sandbox_feature_enabled(cfg.feature_flags)
        baseline_db_path = _resolve_sandbox_baseline_db_path(
            root=root,
            runtime_env=cfg.runtime_env,
            db_path=cfg.db_path,
        )
        if not baseline_db_path.exists():
            raise FileNotFoundError(
                f"sandbox baseline snapshot 不存在，請先執行 sandbox_prepare: {baseline_db_path}"
            )
        if _count_baseline_rows(baseline_db_path) <= 0:
            raise ValueError("sandbox baseline snapshot 沒有資料，拒絕建立 sandbox")
        db_path = _resolve_sandbox_db_path(root=root, db_path=cfg.db_path, sandbox_id=sandbox_id)
        _ensure_sandbox_db(baseline_db_path=baseline_db_path, sandbox_db_path=db_path)
        artifact_scope_root = _resolve_sandbox_artifact_root(root=root, sandbox_id=sandbox_id)
        raw_artifact_text = str(artifact_root_raw or "").strip()
        default_artifact_texts = {"", str(cfg.artifact_root), cfg.artifact_root.name}
        if raw_artifact_text in default_artifact_texts:
            effective_artifact_root_raw = str(artifact_scope_root)
    artifact_root = _resolve_artifact_root_within_scope(
        root=root,
        artifact_scope_root=artifact_scope_root,
        artifact_root_raw=effective_artifact_root_raw,
    )
    return UiContext(
        root=root,
        runtime_env=cfg.runtime_env,
        manifest_rel=cfg.manifest_rel,
        workflow=workflow,
        template_version=template_version,
        rule_version=rule_version,
        artifact_root=artifact_root,
        db_path=db_path,
        monthly_p4_test_db_path=_resolve_monthly_p4_test_db_path(db_path),
        sandbox_id=sandbox_id,
        sandbox_baseline_db_path=baseline_db_path,
    )


def _resolve_fetch_range(*, single_date: object, start_day: object, end_day: object) -> tuple[str, str]:
    raw_date = str(single_date or "").strip()
    raw_start = str(start_day or "").strip()
    raw_end = str(end_day or "").strip()
    if raw_date:
        if raw_start or raw_end:
            raise ValueError("date cannot be combined with start_day/end_day")
        return raw_date, raw_date
    if not raw_start or not raw_end:
        raise ValueError("fetch api requires date or both start_day/end_day")
    return raw_start, raw_end


def _ensure_ui_external_fetch_allowed(action: str) -> None:
    if action not in EXTERNAL_FETCH_ACTIONS:
        return
    if str(os.getenv("MDREP_UI_ALLOW_EXTERNAL_FETCH") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    raise PermissionError(f"{action} disabled from UI; use CLI or set MDREP_UI_ALLOW_EXTERNAL_FETCH=1 explicitly")


def _legacy_get_reads_allowed() -> bool:
    return str(os.getenv(LEGACY_GET_READS_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def collect_runtime_status(ctx: UiContext) -> dict[str, Any]:
    health = _sandbox_health(ctx) if ctx.sandbox_id else bootstrap_health(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    summary: dict[str, Any] = {
        "root": str(ctx.root),
        "runtime_env": ctx.runtime_env,
        "manifest": ctx.manifest_rel,
        "canonical_source": "sqlite",
        "workflow": ctx.workflow,
        "template_version": ctx.template_version,
        "rule_version": ctx.rule_version,
        "artifact_root": str(ctx.artifact_root),
        "sandbox": {
            "id": ctx.sandbox_id,
            "enabled": bool(ctx.sandbox_id),
            "db_path": str(ctx.db_path or ""),
            "baseline_db_path": str(ctx.sandbox_baseline_db_path or ""),
        },
        "health": health,
        "recent": {
            "run_log": [],
            "audit_log": [],
            "publish_runs": [],
            "evidence_index": [],
        },
        "tab4_delivery": {
            "ready": False,
            "reason": "pending_delivery",
            "updated_at": "",
            "last_delivery_run_id": "",
            "last_change_run_id": "",
            "delivery_snapshot_token": "",
            "delivery_row_count": 0,
            "delivery_source_db_hash": "",
            "delivery_template_version": "",
            "delivery_rule_version": "",
        },
    }

    checks = health.get("checks") if isinstance(health, dict) else None
    db_path_text = ""
    if isinstance(checks, dict):
        db_path_text = str(checks.get("db_path") or "")
    if ctx.db_path is not None:
        db_path_text = str(ctx.db_path)
    if not db_path_text:
        return summary

    db_path = Path(db_path_text)
    if not db_path.exists():
        return summary

    repo = SQLiteRepository(db_path, project_root=ctx.root)
    conn = sqlite3.connect(str(db_path))
    try:
        summary["recent"]["run_log"] = _read_recent_rows(
            conn,
            """
            SELECT run_id, run_type, workflow, status, created_at
            FROM run_log
            WHERE workflow = ?
            ORDER BY created_at DESC
            LIMIT 8
            """,
            (ctx.workflow,),
        )
        summary["recent"]["audit_log"] = _read_recent_rows(
            conn,
            """
            SELECT event_type, scope, status, json_extract(payload_json, '$.workflow') AS workflow, created_at
            FROM audit_log
            WHERE scope LIKE ? OR (scope = 'service' AND json_extract(payload_json, '$.workflow') = ?)
            ORDER BY id DESC
            LIMIT 8
            """,
            (f"{ctx.workflow}:%", ctx.workflow),
        )
        summary["recent"]["publish_runs"] = _read_recent_rows(
            conn,
            """
            SELECT p.run_id, p.template_id, p.template_version, p.output_path, p.status, p.created_at
            FROM publish_runs p
            JOIN run_log r ON r.run_id = p.run_id
            WHERE r.workflow = ?
            ORDER BY p.id DESC
            LIMIT 8
            """,
            (ctx.workflow,),
        )
        summary["recent"]["evidence_index"] = _read_recent_rows(
            conn,
            """
            SELECT e.run_id, e.scope, e.path, e.status, e.created_at
            FROM evidence_index e
            JOIN run_log r ON r.run_id = e.run_id
            WHERE r.workflow = ?
            ORDER BY e.id DESC
            LIMIT 8
            """,
            (ctx.workflow,),
        )
        if ctx.workflow == "dsp":
            # 讓前端可從 status 直接判斷 Tab4 是否已完成交付。
            summary["tab4_delivery"] = repo.get_tab4_delivery_state(conn, ctx.workflow)
    finally:
        conn.close()
    return summary


def collect_workflow_frame(
    ctx: UiContext,
    *,
    main_tab: str = "",
    period_week_start: str | None = None,
    period_week_end: str | None = None,
    row_limit: int | None = None,
) -> dict[str, Any]:
    health = _sandbox_health(ctx) if ctx.sandbox_id else bootstrap_health(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    cfg = build_config(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    summary: dict[str, Any] = {
        "root": str(ctx.root),
        "runtime_env": ctx.runtime_env,
        "manifest": ctx.manifest_rel,
        "canonical_source": "sqlite",
        "workflow": ctx.workflow,
        "template_version": ctx.template_version,
        "rule_version": ctx.rule_version,
        "artifact_root": str(ctx.artifact_root),
        "sandbox": {
            "id": ctx.sandbox_id,
            "enabled": bool(ctx.sandbox_id),
            "db_path": str(ctx.db_path or ""),
            "baseline_db_path": str(ctx.sandbox_baseline_db_path or ""),
        },
        "health": health,
        "columns": [],
        "rows": [],
        "row_count": 0,
        "pivot_preview": [],
        "tab4_preview_contract": {
            "kind": "template_preview",
            "note": "template layout rendered from canonical rows",
        },
    }

    checks = health.get("checks") if isinstance(health, dict) else None
    db_path_text = ""
    if isinstance(checks, dict):
        db_path_text = str(checks.get("db_path") or "")
    if ctx.db_path is not None:
        db_path_text = str(ctx.db_path)
    if not db_path_text:
        return summary

    db_path = Path(db_path_text)
    if not db_path.exists():
        return summary

    ssp_excluding_fact_rows: list[dict[str, Any]] = []
    try:
        service = _build_service(
            ctx.root,
            ctx.manifest_rel,
            ctx.runtime_env,
            db_path=db_path,
            monthly_p4_test_db_path=ctx.monthly_p4_test_db_path,
        )
        repo = service.repo
        ssp_rows_period_scoped = False
        ssp_anomaly_rows_compacted = False
        if ctx.workflow == "ssp":
            if main_tab == "ssp_ad_group":
                rows = []
                columns = []
                summary["source_table"] = "ssp_ad_group_daily_metrics"
                summary["field_names"] = []
                summary["manual_fields"] = []
            else:
                if main_tab == "ssp_anomaly":
                    field_names = list(repo.workflow_columns("ssp"))
                    with repo.connect() as conn:
                        rows, ssp_excluding_fact_rows = repo.read_compact_ssp_anomaly_pair_for_period_in_tx(
                            conn,
                            start_day=period_week_start or "",
                            end_day=period_week_end or "",
                        )
                        if not rows and period_week_start and period_week_end:
                            fallback_day = repo.resolve_latest_ssp_raw_day_in_tx(conn)
                            if fallback_day:
                                rows, ssp_excluding_fact_rows = repo.read_compact_ssp_anomaly_pair_for_period_in_tx(
                                    conn,
                                    start_day=fallback_day,
                                    end_day=fallback_day,
                                )
                                summary["period_fallback"] = {
                                    "workflow": "ssp",
                                    "reason": "selected_period_has_no_rows",
                                    "requested_start": period_week_start,
                                    "requested_end": period_week_end,
                                    "fallback_start": fallback_day,
                                    "fallback_end": fallback_day,
                                    "row_count": len(rows),
                                }
                                period_week_start = fallback_day
                                period_week_end = fallback_day
                        raw_including_row_count = repo.count_ssp_raw_rows_for_period_in_tx(
                            conn,
                            start_day=period_week_start or "",
                            end_day=period_week_end or "",
                        )
                    if rows:
                        columns = ["row_order", *field_names, "updated_at"]
                        summary["source_table"] = "ssp_raw"
                        summary["field_names"] = field_names
                        summary["manual_fields"] = []
                        summary["ssp_excluding_padding_rows"] = ssp_excluding_fact_rows
                        summary["ssp_padding_scope"] = {
                            "default": "including_padding",
                            "including_row_count": raw_including_row_count,
                            "excluding_row_count": raw_including_row_count,
                            "request_source": "including_padding",
                            "metric_source": "excluding_padding",
                            "including_compact_row_count": len(rows),
                            "excluding_compact_row_count": len(ssp_excluding_fact_rows),
                        }
                        ssp_rows_period_scoped = True
                        ssp_anomaly_rows_compacted = True
                    else:
                        snapshot = service.resolve_ssp_effective_snapshot()
                        rows = list(snapshot["rows"])
                        columns = list(snapshot["columns"])
                        summary["source_table"] = str(snapshot["source"])
                        summary["field_names"] = list(snapshot["field_names"])
                        summary["manual_fields"] = list(snapshot["manual_fields"])
                else:
                    snapshot = service.resolve_ssp_effective_snapshot()
                    rows = list(snapshot["rows"])
                    columns = list(snapshot["columns"])
                    summary["source_table"] = str(snapshot["source"])
                    summary["field_names"] = list(snapshot["field_names"])
                    summary["manual_fields"] = list(snapshot["manual_fields"])
                summary["ssp_media_demand"] = repo.resolve_ssp_media_demand_config(
                    ctx.runtime_env,
                    cfg.data_seed_root,
                )
                if main_tab == "ssp_anomaly" and not ssp_anomaly_rows_compacted:
                    ssp_excluding_fact_rows = repo.read_ssp_performance_facts(
                        dataset="placement_hourly",
                        padding_scope="excluding_padding",
                        start_day=period_week_start or "",
                        end_day=period_week_end or "",
                    )
                    summary["ssp_padding_scope"] = {
                        "default": "including_padding",
                        "including_row_count": len(rows),
                        "excluding_row_count": len(ssp_excluding_fact_rows),
                        "request_source": "including_padding",
                        "metric_source": "excluding_padding",
                    }
            if main_tab == "ssp_ad_group":
                summary["ssp_ad_group_monitor"] = service.build_ssp_ad_group_monitor_snapshot(
                    start_day=period_week_start or "",
                    end_day=period_week_end or "",
                )
        else:
            rows = repo.read_canonical_rows(ctx.workflow)
            columns = ["row_order", *repo.canonical_columns, "updated_at"]
            if ctx.workflow == "dsp":
                columns.extend(["系統最終經銷商", "人工歸屬修正", "歸屬狀態", "歸屬修正批次"])
            summary["field_names"] = list(repo.canonical_columns)
            summary["manual_fields"] = [] if ctx.workflow == "dsp" else list(repo.modify_allowed_columns)
        if ctx.workflow == "dsp":
            rows = _filter_rows_by_date_range(
                rows,
                start_day=period_week_start,
                end_day=period_week_end,
            )
        if ctx.workflow == "ssp" and not ssp_rows_period_scoped:
            original_rows = rows
            rows = _filter_rows_by_date_range(
                rows,
                start_day=period_week_start,
                end_day=period_week_end,
            )
            if not rows and original_rows and period_week_start and period_week_end:
                fallback_day, fallback_rows = _latest_day_rows(original_rows)
                rows = fallback_rows
                summary["period_fallback"] = {
                    "workflow": "ssp",
                    "reason": "selected_period_has_no_rows",
                    "requested_start": period_week_start,
                    "requested_end": period_week_end,
                    "fallback_start": fallback_day,
                    "fallback_end": fallback_day,
                    "row_count": len(rows),
                }
        row_count = len(rows)
        if (
            ctx.workflow == "ssp"
            and main_tab == "ssp_anomaly"
            and not ssp_anomaly_rows_compacted
            and isinstance(summary.get("ssp_padding_scope"), dict)
        ):
            raw_including_row_count = row_count
            merged_excluding_rows = _merge_ssp_excluding_padding_rows(
                including_rows=rows,
                excluding_rows=ssp_excluding_fact_rows,
            )
            rows = _compact_ssp_anomaly_rows(rows)
            summary["ssp_excluding_padding_rows"] = _compact_ssp_anomaly_rows(merged_excluding_rows)
            row_count = len(rows)
            padding_meta = dict(summary["ssp_padding_scope"])
            padding_meta["including_row_count"] = raw_including_row_count
            padding_meta["excluding_row_count"] = len(merged_excluding_rows)
            padding_meta["including_compact_row_count"] = row_count
            padding_meta["excluding_compact_row_count"] = len(summary.get("ssp_excluding_padding_rows") or [])
            summary["ssp_padding_scope"] = padding_meta
        returned_row_count = len(rows)
        if ctx.workflow == "dsp" and row_limit is not None and row_limit > 0:
            rows = rows[:row_limit]
            returned_row_count = len(rows)
        summary["columns"] = columns
        summary["rows"] = rows
        summary["row_count"] = row_count
        summary["returned_row_count"] = returned_row_count
        summary["pivot_preview"] = [
            {"label": "row_count", "value": row_count},
            {"label": "workflow", "value": ctx.workflow},
            {"label": "template_version", "value": ctx.template_version},
            {"label": "rule_version", "value": ctx.rule_version},
        ]
        if ctx.workflow == "dsp":
            if period_week_start and period_week_end:
                summary["dsp_order_attribution"] = service.build_dsp_order_attribution_snapshot(
                    week_start=period_week_start,
                    week_end=period_week_end,
                )
            with repo.connect() as conn:
                # Tab4 解鎖狀態要跟最新 run_log 同步，供前端鎖定/解鎖顯示。
                tab4_delivery_state = repo.get_tab4_delivery_state(conn, ctx.workflow)
                summary["tab4_delivery"] = tab4_delivery_state
                summary["tab4_delivery_snapshot"] = {
                    "delivery_snapshot_token": str(tab4_delivery_state.get("delivery_snapshot_token") or ""),
                    "delivery_run_id": str(tab4_delivery_state.get("last_delivery_run_id") or ""),
                    "delivery_row_count": int(tab4_delivery_state.get("delivery_row_count") or 0),
                    "delivery_ready": bool(tab4_delivery_state.get("ready")),
                    "delivery_reason": str(tab4_delivery_state.get("reason") or ""),
                    "delivery_week_start": str(tab4_delivery_state.get("delivery_week_start") or ""),
                    "delivery_week_end": str(tab4_delivery_state.get("delivery_week_end") or ""),
                }
            canonical_rows = repo.read_canonical_rows(ctx.workflow)
            fallback_year = max(
                (resolved[0] for row in canonical_rows if (resolved := _resolve_year_month(row)) is not None),
                default=date.today().year,
            )
            if period_week_start and period_week_end:
                template_summary, template_detail = service.build_dsp_tab4_preview_payload_for_period(
                    rows=canonical_rows,
                    week_start=period_week_start,
                    week_end=period_week_end,
                    fallback_year=fallback_year,
                )
            else:
                template_summary, template_detail = service.build_dsp_tab4_preview_payload(
                    rows=canonical_rows,
                    fallback_year=fallback_year,
                )
            summary["tab4_preview_template_summary"] = template_summary
            summary["tab4_preview_template_detail"] = template_detail
        if ctx.workflow == "monthly" and main_tab == "monthly_charts":
            summary["monthly_charts"] = service.build_monthly_charts_snapshot()
        elif ctx.workflow == "monthly":
            summary["monthly_p4"] = service.build_monthly_p4_snapshot(
                week_start=period_week_start,
                week_end=period_week_end,
            )
            summary["monthly_p4_test"] = service.build_monthly_p4_snapshot(
                week_start=period_week_start,
                week_end=period_week_end,
                manual_source="test",
            )
    except Exception as exc:
        summary["frame_error"] = str(exc)
    return summary


def collect_ssp_media_demand_view(
    ctx: UiContext,
    *,
    category: str,
    source: str,
    start_date: str,
    end_date: str,
    scope_mode: str,
    day_limit: int,
    threshold: float,
    only_unmet: bool,
) -> dict[str, Any]:
    health = _sandbox_health(ctx) if ctx.sandbox_id else bootstrap_health(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    cfg = build_config(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    checks = health.get("checks") if isinstance(health, dict) else None
    db_path_text = str(checks.get("db_path") or "") if isinstance(checks, dict) else ""
    if ctx.db_path is not None:
        db_path_text = str(ctx.db_path)
    if not db_path_text:
        return {"view": {}, "config": {}}
    db_path = Path(db_path_text)
    if not db_path.exists():
        return {"view": {}, "config": {}}

    repo = SQLiteRepository(db_path, project_root=ctx.root)
    config = repo.resolve_ssp_media_demand_config(ctx.runtime_env, cfg.data_seed_root)
    view = repo.resolve_ssp_media_demand_view(
        runtime_env=ctx.runtime_env,
        data_seed_root=cfg.data_seed_root,
        category=category,
        source=source,
        start_date=start_date,
        end_date=end_date,
        scope_mode=scope_mode,
        day_limit=day_limit,
        threshold=threshold,
        only_unmet=only_unmet,
    )
    return {
        "config": config,
        "view": view,
    }


def reset_sandbox(ctx: UiContext) -> dict[str, Any]:
    if not ctx.sandbox_id:
        raise ValueError("sandbox_reset 需要 sandbox 參數")
    if ctx.db_path is None or ctx.sandbox_baseline_db_path is None:
        raise ValueError("sandbox context 不完整")
    removed_artifacts = _remove_dir_contents(ctx.artifact_root)
    ctx.artifact_root.mkdir(parents=True, exist_ok=True)
    _copy_sqlite_db(source=ctx.sandbox_baseline_db_path, target=ctx.db_path)
    return {
        "status": "ok",
        "sandbox": ctx.sandbox_id,
        "db_path": str(ctx.db_path),
        "baseline_db_path": str(ctx.sandbox_baseline_db_path),
        "artifact_root": str(ctx.artifact_root),
        "removed_artifact_entries": removed_artifacts,
    }


def dispatch_action(ctx: UiContext, payload: dict[str, Any]) -> dict[str, Any]:
    action = str(payload.get("action") or "").strip()
    if not action:
        raise ValueError("action required")

    workflow = str(payload.get("workflow") or ctx.workflow)
    template_version = str(payload.get("template_version") or ctx.template_version)
    rule_version = str(payload.get("rule_version") or ctx.rule_version)
    main_tab = str(payload.get("main_tab") or "")
    sub_tab = str(payload.get("sub_tab") or "")

    if action == "sandbox_prepare":
        _ensure_sandbox_feature_enabled(get_feature_flags(ctx.root, ctx.manifest_rel, ctx.runtime_env))
        return _prepare_sandbox_baseline_snapshot(
            root=ctx.root,
            manifest_rel=ctx.manifest_rel,
            runtime_env=ctx.runtime_env,
            force=payload.get("force") is True,
        )
    if action == "bootstrap":
        if ctx.sandbox_id:
            raise ValueError("sandbox 模式禁止 bootstrap，請先用非 sandbox 入口準備 baseline")
        return bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
    if action == "health":
        return _sandbox_health(ctx) if ctx.sandbox_id else bootstrap_health(ctx.root, ctx.manifest_rel, ctx.runtime_env)

    with _sandbox_action_lock(ctx, action):
        return _dispatch_mutating_action(
            ctx=ctx,
            payload=payload,
            action=action,
            workflow=workflow,
            template_version=template_version,
            rule_version=rule_version,
            main_tab=main_tab,
            sub_tab=sub_tab,
        )


def _dispatch_mutating_action(
    *,
    ctx: UiContext,
    payload: dict[str, Any],
    action: str,
    workflow: str,
    template_version: str,
    rule_version: str,
    main_tab: str,
    sub_tab: str,
) -> dict[str, Any]:
    _ensure_ui_external_fetch_allowed(action)

    if action == "sandbox_reset":
        return reset_sandbox(ctx)
    if action == "seed_rebuild":
        if not ctx.sandbox_id:
            bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
        service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
        seed_root_raw = payload.get("seed_root")
        seed_manifest_raw = payload.get("seed_manifest_rel")
        if not isinstance(seed_manifest_raw, str):
            seed_manifest_raw = payload.get("seed_manifest")
        seed_root_override = str(seed_root_raw).strip() if isinstance(seed_root_raw, str) and seed_root_raw.strip() else None
        seed_manifest_rel = str(seed_manifest_raw).strip() if isinstance(seed_manifest_raw, str) and seed_manifest_raw.strip() else "manifests/seed_manifest.json"
        return rebuild_canonical_from_seed(
            ctx.root,
            ctx.manifest_rel,
            service=service,
            seed_root_override=seed_root_override,
            seed_manifest_rel=seed_manifest_rel,
            workflow_filter=[workflow],
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "seed_promote_live":
        if ctx.sandbox_id:
            raise ValueError("sandbox 模式禁止 seed_promote_live")
        bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
        service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
        seed_root_raw = payload.get("seed_root")
        source_db_raw = payload.get("source_db_rel")
        seed_root_override = str(seed_root_raw).strip() if isinstance(seed_root_raw, str) and seed_root_raw.strip() else None
        source_db_rel = str(source_db_raw).strip() if isinstance(source_db_raw, str) and source_db_raw.strip() else None
        return promote_seed_canonical_to_live(
            ctx.root,
            ctx.manifest_rel,
            service=service,
            seed_root_override=seed_root_override,
            source_db_rel=source_db_rel,
            workflow=workflow,
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "fetch_ssp_api":
        if not ctx.sandbox_id:
            bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
        if workflow != "ssp":
            raise ValueError("fetch_ssp_api only supports ssp workflow")
        if payload.get("mdreport_config") not in (None, "") or payload.get("mdreportConfig") not in (None, ""):
            raise ValueError("mdreport-config 已移除；請改用 email/password 或對應環境變數")
        service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
        start_day, end_day = _resolve_fetch_range(
            single_date=payload.get("date"),
            start_day=payload.get("start_day") or payload.get("startDay"),
            end_day=payload.get("end_day") or payload.get("endDay"),
        )
        return service.fetch_ssp_api(
            start_day=start_day,
            end_day=end_day,
            template_version=template_version,
            rule_version=rule_version,
            email=str(payload.get("email") or "").strip() or None,
            password=str(payload.get("password") or "").strip() or None,
            scope_check_url=str(payload.get("scope_check_url") or payload.get("scopeCheckUrl") or "").strip() or None,
            api_base_url=str(payload.get("api_base_url") or payload.get("apiBaseUrl") or "").strip() or None,
            auth_decrypt_key=str(payload.get("auth_decrypt_key") or payload.get("authDecryptKey") or "").strip() or None,
            service_id=int(payload["service_id"]) if payload.get("service_id") not in (None, "") else (int(payload["serviceId"]) if payload.get("serviceId") not in (None, "") else None),
            source_name=str(payload.get("source_name") or payload.get("sourceName") or "").strip() or None,
            timeout_seconds=int(payload["timeout_seconds"]) if payload.get("timeout_seconds") not in (None, "") else (int(payload["timeoutSeconds"]) if payload.get("timeoutSeconds") not in (None, "") else None),
        )
    if action == "fetch_ssp_excluding_padding_api":
        if not ctx.sandbox_id:
            bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
        if workflow != "ssp":
            raise ValueError("fetch_ssp_excluding_padding_api only supports ssp workflow")
        service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
        start_day, end_day = _resolve_fetch_range(
            single_date=payload.get("date"),
            start_day=payload.get("start_day") or payload.get("startDay"),
            end_day=payload.get("end_day") or payload.get("endDay"),
        )
        return service.fetch_ssp_excluding_padding_api(
            start_day=start_day,
            end_day=end_day,
            template_version=template_version,
            rule_version=rule_version,
            email=str(payload.get("email") or "").strip() or None,
            password=str(payload.get("password") or "").strip() or None,
            scope_check_url=str(payload.get("scope_check_url") or payload.get("scopeCheckUrl") or "").strip() or None,
            api_base_url=str(payload.get("api_base_url") or payload.get("apiBaseUrl") or "").strip() or None,
            auth_decrypt_key=str(payload.get("auth_decrypt_key") or payload.get("authDecryptKey") or "").strip() or None,
            service_id=int(payload["service_id"]) if payload.get("service_id") not in (None, "") else (int(payload["serviceId"]) if payload.get("serviceId") not in (None, "") else None),
            source_name=str(payload.get("source_name") or payload.get("sourceName") or "").strip() or None,
            timeout_seconds=int(payload["timeout_seconds"]) if payload.get("timeout_seconds") not in (None, "") else (int(payload["timeoutSeconds"]) if payload.get("timeoutSeconds") not in (None, "") else None),
        )
    if action == "fetch_ssp_ad_group_api":
        if not ctx.sandbox_id:
            bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
        if workflow != "ssp":
            raise ValueError("fetch_ssp_ad_group_api only supports ssp workflow")
        service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
        start_day, end_day = _resolve_fetch_range(
            single_date=payload.get("date"),
            start_day=payload.get("start_day") or payload.get("startDay") or payload.get("period_week_start"),
            end_day=payload.get("end_day") or payload.get("endDay") or payload.get("period_week_end"),
        )
        zone_group_id = int(payload.get("zone_group_id") or payload.get("zoneGroupId") or 0)
        if zone_group_id <= 0:
            raise ValueError("zone_group_id required")
        target_day = str(payload.get("date") or payload.get("targetDate") or end_day).strip() or end_day
        return service.fetch_ssp_ad_group_api(
            zone_group_id=zone_group_id,
            start_day=target_day,
            end_day=target_day,
            template_version=template_version,
            rule_version=rule_version,
            email=str(payload.get("email") or "").strip() or None,
            password=str(payload.get("password") or "").strip() or None,
            scope_check_url=str(payload.get("scope_check_url") or payload.get("scopeCheckUrl") or "").strip() or None,
            api_base_url=str(payload.get("api_base_url") or payload.get("apiBaseUrl") or "").strip() or None,
            auth_decrypt_key=str(payload.get("auth_decrypt_key") or payload.get("authDecryptKey") or "").strip() or None,
            service_id=int(payload["service_id"]) if payload.get("service_id") not in (None, "") else (int(payload["serviceId"]) if payload.get("serviceId") not in (None, "") else None),
            source_name=str(payload.get("source_name") or payload.get("sourceName") or "").strip() or None,
            timeout_seconds=int(payload["timeout_seconds"]) if payload.get("timeout_seconds") not in (None, "") else (int(payload["timeoutSeconds"]) if payload.get("timeoutSeconds") not in (None, "") else None),
        )
    if action == "fetch_dsp_api":
        if not ctx.sandbox_id:
            bootstrap_init(ctx.root, ctx.manifest_rel, ctx.runtime_env)
        if workflow != "dsp":
            raise ValueError("fetch_dsp_api only supports dsp workflow")
        if payload.get("mdreport_config") not in (None, "") or payload.get("mdreportConfig") not in (None, ""):
            raise ValueError("mdreport-config 已移除；請改用 email/password 或對應環境變數")
        service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
        start_day, end_day = _resolve_fetch_range(
            single_date=payload.get("date"),
            start_day=payload.get("start_day") or payload.get("startDay"),
            end_day=payload.get("end_day") or payload.get("endDay"),
        )
        return service.fetch_dsp_api(
            start_day=start_day,
            end_day=end_day,
            template_version=template_version,
            rule_version=rule_version,
            email=str(payload.get("email") or "").strip() or None,
            password=str(payload.get("password") or "").strip() or None,
            scope_check_url=str(payload.get("scope_check_url") or payload.get("scopeCheckUrl") or "").strip() or None,
            api_base_url=str(payload.get("api_base_url") or payload.get("apiBaseUrl") or "").strip() or None,
            auth_decrypt_key=str(payload.get("auth_decrypt_key") or payload.get("authDecryptKey") or "").strip() or None,
            service_id=int(payload["service_id"]) if payload.get("service_id") not in (None, "") else (int(payload["serviceId"]) if payload.get("serviceId") not in (None, "") else None),
            source_name=str(payload.get("source_name") or payload.get("sourceName") or "").strip() or None,
            timeout_seconds=int(payload["timeout_seconds"]) if payload.get("timeout_seconds") not in (None, "") else (int(payload["timeoutSeconds"]) if payload.get("timeoutSeconds") not in (None, "") else None),
        )

    service = _build_service(ctx.root, ctx.manifest_rel, ctx.runtime_env, db_path=ctx.db_path)
    if action in {"dsp_order_attribution_preview", "dsp_order_attribution_confirm"}:
        if workflow != "dsp" or main_tab != "dsp_tab4" or sub_tab != "overview":
            raise ValueError("訂單歸屬修正只能從 DSP Tab4 overview 操作")
        changes = payload.get("changes")
        if not isinstance(changes, list):
            raise ValueError("changes must be list")
        request_week_start = str(payload.get("period_week_start") or payload.get("week_start") or "").strip()
        request_week_end = str(payload.get("period_week_end") or payload.get("week_end") or "").strip()
        actor_email = str(
            payload.get("actor_email")
            or payload.get("actorEmail")
            or os.getenv("MDREP_OPERATOR_EMAIL")
            or os.getenv("USER")
            or "workspace-user"
        ).strip()
        common_args = {
            "workflow": workflow,
            "changes": changes,
            "reason_code": str(payload.get("reason_code") or payload.get("reasonCode") or "").strip(),
            "reason_text": str(payload.get("reason_text") or payload.get("reasonText") or "").strip(),
            "actor_email": actor_email,
            "week_start": request_week_start,
            "week_end": request_week_end,
        }
        if action == "dsp_order_attribution_preview":
            return service.preview_dsp_order_attribution(**common_args)
        return service.confirm_dsp_order_attribution(
            **common_args,
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "ssp_media_save":
        slots = payload.get("ssp_media_slots")
        if not isinstance(slots, list):
            raise ValueError("ssp_media_slots must be list")
        return service.save_ssp_media_slots(
            runtime_env=ctx.runtime_env,
            slots=slots,
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "monthly_p4_save":
        month = str(payload.get("month") or "").strip()
        inputs = payload.get("monthly_p4_inputs")
        if not isinstance(inputs, dict):
            raise ValueError("monthly_p4_inputs must be object")
        return service.save_monthly_p4_manual_inputs(
            month=month,
            inputs=inputs,
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "monthly_p4_test_save":
        month = str(payload.get("month") or "").strip()
        inputs = payload.get("monthly_p4_inputs")
        if not isinstance(inputs, dict):
            raise ValueError("monthly_p4_inputs must be object")
        return service.save_monthly_p4_test_inputs(
            month=month,
            inputs=inputs,
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "monthly_p4_test_template_upload":
        return service.save_monthly_p4_test_template(
            template_kind=str(payload.get("template_kind") or payload.get("templateKind") or "").strip(),
            filename=str(payload.get("filename") or "").strip(),
            content_base64=str(payload.get("content_base64") or payload.get("contentBase64") or "").strip(),
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "monthly_p4_close":
        month = str(payload.get("month") or "").strip()
        return service.close_monthly_p4_month(
            month=month,
            template_version=template_version,
            rule_version=rule_version,
        )
    if action == "save":
        rows = payload.get("rows")
        if not isinstance(rows, list):
            raise ValueError("rows must be list")
        request_week_start = payload.get("period_week_start")
        request_week_end = payload.get("period_week_end")
        if not isinstance(request_week_start, str):
            request_week_start = payload.get("week_start")
        if not isinstance(request_week_end, str):
            request_week_end = payload.get("week_end")
        return service.save(
            workflow=workflow,
            rows=rows,
            template_version=template_version,
            rule_version=rule_version,
            week_start=request_week_start.strip() if isinstance(request_week_start, str) and request_week_start.strip() else None,
            week_end=request_week_end.strip() if isinstance(request_week_end, str) and request_week_end.strip() else None,
        )

    if action == "modify":
        updates = payload.get("updates")
        if not isinstance(updates, list):
            raise ValueError("updates must be list")
        return service.modify(
            workflow=workflow,
            updates=updates,
            template_version=template_version,
            rule_version=rule_version,
        )

    if action == "export":
        request_week_start = payload.get("period_week_start")
        request_week_end = payload.get("period_week_end")
        if not isinstance(request_week_start, str):
            request_week_start = payload.get("week_start")
        if not isinstance(request_week_end, str):
            request_week_end = payload.get("week_end")
        resolved_week_start, resolved_week_end = service._resolve_export_period(
            week_start=request_week_start.strip() if isinstance(request_week_start, str) and request_week_start.strip() else None,
            week_end=request_week_end.strip() if isinstance(request_week_end, str) and request_week_end.strip() else None,
        )
        delivery_meta: dict[str, str] = {}
        if workflow == "dsp":
            delivery_meta = service.validate_dsp_export_request(
                workflow="dsp",
                main_tab=main_tab,
                sub_tab=sub_tab,
                template_version=template_version,
                rule_version=rule_version,
                week_start=resolved_week_start,
                week_end=resolved_week_end,
            )
        return service.export(
            workflow=workflow,
            artifact_root=ctx.artifact_root,
            template_version=template_version,
            rule_version=rule_version,
            week_start=resolved_week_start,
            week_end=resolved_week_end,
            delivery_snapshot_token=delivery_meta.get("delivery_snapshot_token"),
            delivery_run_id=delivery_meta.get("delivery_run_id"),
        )

    if action == "tab4_delivery":
        request_week_start = payload.get("period_week_start")
        request_week_end = payload.get("period_week_end")
        if not isinstance(request_week_start, str):
            request_week_start = payload.get("week_start")
        if not isinstance(request_week_end, str):
            request_week_end = payload.get("week_end")
        return service.mark_tab4_delivery(
            workflow=workflow,
            main_tab=main_tab,
            sub_tab=sub_tab,
            template_version=template_version,
            rule_version=rule_version,
            week_start=request_week_start.strip() if isinstance(request_week_start, str) and request_week_start.strip() else None,
            week_end=request_week_end.strip() if isinstance(request_week_end, str) and request_week_end.strip() else None,
        )

    raise ValueError(f"unsupported action: {action}")


def _resolve_frontend_asset(path: str) -> Path | None:
    # 只允許 frontend/dist 內檔案，避免 path traversal。
    frontend_root = FRONTEND_DIST_DIR.resolve()
    relative = "index.html" if path == "/" else path.lstrip("/")
    candidate = (frontend_root / relative).resolve()
    if candidate.is_dir():
        candidate = (candidate / "index.html").resolve()
    if relative in {"ad-format-performance-hub/external.html", "ad-format-performance-hub/internal.html"}:
        hub_index = (frontend_root / "ad-format-performance-hub" / "index.html").resolve()
        if hub_index.exists() and hub_index.is_file():
            candidate = hub_index
    if (not candidate.exists() or not candidate.is_file()) and relative.startswith("multiforce-gifs/"):
        candidate = (frontend_root / "ad-format-performance-hub" / relative).resolve()
    if not str(candidate).startswith(str(frontend_root)):
        return None
    if not candidate.exists() or not candidate.is_file():
        return None
    return candidate


def _resolve_root_ad_format_hub_alias(path: str) -> Path | None:
    if path not in {"/external.html", "/internal.html"}:
        return None
    hub_index = (FRONTEND_DIST_DIR.resolve() / "ad-format-performance-hub" / "index.html").resolve()
    if hub_index.exists() and hub_index.is_file():
        return hub_index
    return None


def _html_with_hub_base(path: Path) -> str:
    html = path.read_text(encoding="utf-8")
    base_tag = '<base href="/ad-format-performance-hub/" />'
    if "<base " in html:
        return html
    return html.replace("<head>", f"<head>\n    {base_tag}", 1)


def _external_auth_enabled() -> bool:
    return str(os.getenv(EXTERNAL_AUTH_ENABLED_ENV, "1")).strip().lower() not in {"0", "false", "no", "off"}


def _external_auth_secret() -> str:
    configured = str(os.getenv(EXTERNAL_AUTH_SECRET_ENV) or "").strip()
    if configured:
        return configured
    return f"{ROOT_DIR}:{os.getenv('USER', '')}:mdrep-external-auth"


def _external_auth_allowed_domains() -> set[str]:
    raw = str(os.getenv(EXTERNAL_AUTH_ALLOWED_DOMAINS_ENV) or EXTERNAL_AUTH_DEFAULT_DOMAIN)
    return {part.strip().lower().lstrip("@") for part in raw.split(",") if part.strip()}


def _external_auth_primary_domain() -> str:
    allowed_domains = sorted(_external_auth_allowed_domains())
    return allowed_domains[0] if allowed_domains else EXTERNAL_AUTH_DEFAULT_DOMAIN


def _normalize_external_auth_email(account: object) -> str:
    normalized = str(account or "").strip().lower()
    if "@" in normalized:
        raise ValueError(f"請只輸入 @{_external_auth_primary_domain()} 前面的帳號")
    if not re.fullmatch(r"[a-z0-9._-]{1,64}", normalized):
        raise ValueError("帳號只能包含英文字母、數字、點、底線或連字號")
    return f"{normalized}@{_external_auth_primary_domain()}"


def _external_auth_hash(value: str) -> str:
    return hmac.new(_external_auth_secret().encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()


def _generate_external_auth_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _cleanup_external_auth_state(now: float | None = None) -> None:
    current = now or time.time()
    for email, record in list(_EXTERNAL_AUTH_CODES.items()):
        if float(record.get("expires_at") or 0) <= current:
            _EXTERNAL_AUTH_CODES.pop(email, None)
    for token, record in list(_EXTERNAL_AUTH_SESSIONS.items()):
        if float(record.get("expires_at") or 0) <= current:
            _EXTERNAL_AUTH_SESSIONS.pop(token, None)


def _send_external_auth_code(email: str, code: str) -> None:
    smtp_host = str(os.getenv("MDREP_EXTERNAL_AUTH_SMTP_HOST") or os.getenv("SMTP_HOST") or "").strip()
    if not smtp_host:
        raise RuntimeError("尚未設定 SMTP，請設定 MDREP_EXTERNAL_AUTH_SMTP_HOST")

    smtp_port = int(str(os.getenv("MDREP_EXTERNAL_AUTH_SMTP_PORT") or os.getenv("SMTP_PORT") or "587"))
    smtp_user = str(os.getenv("MDREP_EXTERNAL_AUTH_SMTP_USER") or os.getenv("SMTP_USER") or "").strip()
    smtp_password = str(os.getenv("MDREP_EXTERNAL_AUTH_SMTP_PASSWORD") or os.getenv("SMTP_PASSWORD") or "")
    sender = str(os.getenv("MDREP_EXTERNAL_AUTH_FROM") or smtp_user or "no-reply@holmesmind.com").strip()
    use_tls = str(os.getenv("MDREP_EXTERNAL_AUTH_SMTP_TLS") or "1").strip().lower() not in {"0", "false", "no", "off"}

    message = EmailMessage()
    message["From"] = sender
    message["To"] = email
    message["Subject"] = "MDreport 登入驗證碼"
    message.set_content(
        "\n".join(
            [
                "你的 MDreport 登入驗證碼如下：",
                "",
                code,
                "",
                "此驗證碼 10 分鐘內有效。若不是你本人操作，請忽略此信。",
            ]
        )
    )
    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as smtp:
        if use_tls:
            smtp.starttls()
        if smtp_user or smtp_password:
            smtp.login(smtp_user, smtp_password)
        smtp.send_message(message)


def _request_external_auth_code(email_raw: object) -> dict[str, Any]:
    email = _normalize_external_auth_email(email_raw)
    code = _generate_external_auth_code()
    now = time.time()
    with _EXTERNAL_AUTH_LOCK:
        _cleanup_external_auth_state(now)
        _EXTERNAL_AUTH_CODES[email] = {
            "code_hash": _external_auth_hash(f"{email}:{code}"),
            "expires_at": now + EXTERNAL_AUTH_CODE_TTL_SECONDS,
            "attempts": 0,
        }
    _send_external_auth_code(email, code)
    return {"email": email, "expires_in": EXTERNAL_AUTH_CODE_TTL_SECONDS}


def _verify_external_auth_code(email_raw: object, code_raw: object) -> str:
    email = _normalize_external_auth_email(email_raw)
    code = str(code_raw or "").strip()
    if not re.fullmatch(r"\d{6}", code):
        raise ValueError("請輸入 6 位數驗證碼")
    now = time.time()
    with _EXTERNAL_AUTH_LOCK:
        _cleanup_external_auth_state(now)
        record = _EXTERNAL_AUTH_CODES.get(email)
        if not record:
            raise PermissionError("驗證碼已失效，請重新索取")
        attempts = int(record.get("attempts") or 0) + 1
        record["attempts"] = attempts
        if attempts > EXTERNAL_AUTH_MAX_ATTEMPTS:
            _EXTERNAL_AUTH_CODES.pop(email, None)
            raise PermissionError("驗證碼錯誤次數過多，請重新索取")
        expected = str(record.get("code_hash") or "")
        actual = _external_auth_hash(f"{email}:{code}")
        if not hmac.compare_digest(expected, actual):
            raise PermissionError("驗證碼錯誤")
        _EXTERNAL_AUTH_CODES.pop(email, None)
        token = secrets.token_urlsafe(32)
        _EXTERNAL_AUTH_SESSIONS[token] = {
            "email": email,
            "expires_at": now + EXTERNAL_AUTH_SESSION_TTL_SECONDS,
        }
        return token


def _external_auth_cookie_header(token: str, handler: BaseHTTPRequestHandler) -> str:
    secure = str(handler.headers.get("X-Forwarded-Proto") or "").lower() == "https"
    parts = [
        f"{EXTERNAL_AUTH_COOKIE}={token}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={EXTERNAL_AUTH_SESSION_TTL_SECONDS}",
    ]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def _external_auth_session_email(handler: BaseHTTPRequestHandler) -> str:
    raw_cookie = handler.headers.get("Cookie", "")
    cookie = SimpleCookie()
    cookie.load(raw_cookie)
    morsel = cookie.get(EXTERNAL_AUTH_COOKIE)
    if morsel is None:
        return ""
    token = str(morsel.value or "")
    now = time.time()
    with _EXTERNAL_AUTH_LOCK:
        _cleanup_external_auth_state(now)
        record = _EXTERNAL_AUTH_SESSIONS.get(token)
        if not record:
            return ""
        return str(record.get("email") or "")


def _is_ad_format_performance_hub_path(path: str) -> bool:
    return path.startswith("/ad-format-performance-hub/") or path in {"/external.html", "/internal.html"}


def _external_auth_login_page() -> str:
    domain = _external_auth_primary_domain()
    return f"""<!doctype html>
<html lang="zh-Hant">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>MDreport 登入審核</title>
    <style>
      :root {{ color-scheme: light; font-family: "Avenir Next", "Segoe UI", sans-serif; --ink: #0d0d0d; --muted: #666f76; --line: #d9e1e7; --surface: #f5f7f8; --accent: #ff7a1a; --accent-dark: #df5d00; --accent-soft: #fff0e5; }}
      body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: linear-gradient(180deg, #ffffff 0%, #f7f8f9 46%, #eef3f5 100%); color: var(--ink); }}
      body::before {{ content: ""; position: fixed; inset: 0; background: radial-gradient(720px 420px at 92% -8%, #ff7a1a2c 0%, transparent 62%), radial-gradient(760px 480px at 82% 34%, #ff7a1a16 0%, transparent 68%), linear-gradient(90deg, transparent 0%, #ff7a1a08 76%, #ff7a1a10 100%); pointer-events: none; }}
      main {{ position: relative; width: min(430px, calc(100vw - 32px)); background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 30px; box-shadow: 0 18px 52px #0d0d0d18; }}
      .brand {{ display: inline-flex; align-items: center; gap: 8px; margin-bottom: 18px; padding: 7px 12px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-dark); font-size: 13px; font-weight: 800; }}
      .brand-dot {{ width: 8px; height: 8px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 4px #ff7a1a22; }}
      h1 {{ margin: 0 0 8px; font-size: 25px; line-height: 1.25; letter-spacing: 0; }}
      p {{ margin: 0 0 22px; color: var(--muted); line-height: 1.65; }}
      label {{ display: block; margin: 14px 0 6px; font-weight: 800; font-size: 14px; color: #2b3338; }}
      .email-row {{ display: flex; align-items: stretch; width: 100%; border: 1px solid #c9d3da; border-radius: 8px; background: #fff; overflow: hidden; box-sizing: border-box; }}
      .email-row:focus-within {{ border-color: var(--accent); box-shadow: 0 0 0 3px #ff7a1a24; }}
      input {{ width: 100%; min-width: 0; box-sizing: border-box; border: 1px solid #c9d3da; border-radius: 8px; padding: 12px 13px; font: inherit; color: var(--ink); }}
      .email-row input {{ border: 0; border-radius: 0; }}
      .suffix {{ display: grid; place-items: center; padding: 0 12px; border-left: 1px solid #e3e9ee; background: var(--surface); color: #4d4d4d; font-size: 14px; white-space: nowrap; }}
      button {{ width: 100%; margin-top: 16px; border: 0; border-radius: 999px; padding: 12px 14px; font: inherit; font-weight: 800; color: #fff; background: var(--accent); cursor: pointer; box-shadow: 0 6px 14px #ff7a1a28; }}
      button:disabled {{ opacity: .62; cursor: wait; }}
      .muted {{ margin-top: 14px; font-size: 13px; color: #72858e; }}
      .status {{ min-height: 22px; margin-top: 14px; font-size: 14px; color: var(--accent-dark); }}
      .error {{ color: #b42318; }}
      [hidden] {{ display: none; }}
    </style>
  </head>
  <body>
    <main>
      <div class="brand"><span class="brand-dot"></span>DSP Performance Hub</div>
      <h1>MDreport 登入審核</h1>
      <p>請輸入公司帳號，系統會寄送驗證碼到你的 Clickforce 信箱。</p>
      <form id="emailForm">
        <label for="account">Clickforce 帳號</label>
        <div class="email-row">
          <input id="account" name="account" type="text" inputmode="email" autocomplete="username" autocapitalize="none" spellcheck="false" pattern="[A-Za-z0-9._-]+" required />
          <span class="suffix">@{domain}</span>
        </div>
        <button type="submit">寄送驗證碼</button>
      </form>
      <form id="codeForm" hidden>
        <label for="code">驗證碼</label>
        <input id="code" name="code" inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" autocomplete="one-time-code" required />
        <button type="submit">驗證並進入</button>
      </form>
      <div id="status" class="status" role="status"></div>
      <div class="muted">只需輸入 @ 前面的帳號，不要輸入完整 email。</div>
    </main>
    <script>
      const emailForm = document.getElementById("emailForm");
      const codeForm = document.getElementById("codeForm");
      const statusEl = document.getElementById("status");
      let pendingEmail = "";
      async function postJson(url, payload) {{
        const resp = await fetch(url, {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify(payload),
        }});
        const data = await resp.json().catch(() => ({{}}));
        if (!resp.ok) throw new Error(data.message || "操作失敗，請稍後再試");
        return data;
      }}
      function setStatus(message, isError = false) {{
        statusEl.textContent = message;
        statusEl.className = isError ? "status error" : "status";
      }}
      emailForm.addEventListener("submit", async (event) => {{
        event.preventDefault();
        const button = emailForm.querySelector("button");
        pendingEmail = emailForm.account.value.trim();
        button.disabled = true;
        setStatus("正在寄送驗證碼...");
        try {{
          await postJson("/api/external-auth/request-code", {{ account: pendingEmail }});
          codeForm.hidden = false;
          codeForm.code.focus();
          setStatus("驗證碼已寄出，請查看信箱。");
        }} catch (error) {{
          setStatus(error.message, true);
        }} finally {{
          button.disabled = false;
        }}
      }});
      codeForm.addEventListener("submit", async (event) => {{
        event.preventDefault();
        const button = codeForm.querySelector("button");
        button.disabled = true;
        setStatus("正在驗證...");
        try {{
          await postJson("/api/external-auth/verify", {{ account: pendingEmail, code: codeForm.code.value.trim() }});
          window.location.reload();
        }} catch (error) {{
          setStatus(error.message, true);
        }} finally {{
          button.disabled = false;
        }}
      }});
    </script>
  </body>
</html>
"""


def _frontend_unavailable_page() -> str:
    return """<!doctype html>
<html lang="zh-Hant">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>MDREP Frontend Unavailable</title>
    <style>
      body { margin: 24px; font-family: "Avenir Next", "Segoe UI", sans-serif; color: #1f2937; }
      code { background: #eef2ff; border-radius: 6px; padding: 2px 6px; }
    </style>
  </head>
  <body>
    <h1>React frontend artifact not found</h1>
    <p>請先在 <code>frontend</code> 執行 <code>pnpm build</code>，再由本 UI shell 提供靜態前端入口。</p>
    <p>backend runtime API 仍可用：<code>/api/status</code>、<code>/api/frame</code>、<code>/api/action</code></p>
  </body>
</html>
"""


class UiRequestHandler(BaseHTTPRequestHandler):
    server_version = "MDREPUIShell/0.2.0"

    def _accepts_gzip(self) -> bool:
        raw = str(self.headers.get("Accept-Encoding") or "")
        gzip_quality: float | None = None
        wildcard_quality: float | None = None
        for item in raw.lower().split(","):
            encoding, *params = (part.strip() for part in item.split(";"))
            if encoding not in {"gzip", "*"}:
                continue
            quality = 1.0
            for param in params:
                if param.startswith("q="):
                    try:
                        quality = float(param[2:])
                    except ValueError:
                        quality = 0.0
            if encoding == "gzip":
                gzip_quality = quality
            else:
                wildcard_quality = quality
        accepted_quality = gzip_quality if gzip_quality is not None else wildcard_quality
        return accepted_quality is not None and accepted_quality > 0

    def _json(self, status: int, payload: dict[str, Any], *, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        use_gzip = len(body) >= JSON_GZIP_MIN_BYTES and self._accepts_gzip()
        if use_gzip:
            body = gzip.compress(body, compresslevel=5, mtime=0)
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Vary", "Accept-Encoding")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html_response(self, html: str, *, status: int = HTTPStatus.OK, headers: dict[str, str] | None = None) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file_response(self, path: Path, *, as_attachment: bool = False) -> None:
        body = path.read_bytes()
        content_type, _ = mimetypes.guess_type(str(path))
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        if as_attachment:
            safe_name = path.name.replace("\"", "")
            ascii_name = safe_name.encode("ascii", "ignore").decode("ascii") or "export.xlsx"
            self.send_header(
                "Content-Disposition",
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(safe_name)}",
            )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_payload(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        payload = json.loads(raw.decode("utf-8") if raw else "{}")
        if not isinstance(payload, dict):
            raise ValueError("payload must be object")
        return payload

    def _legacy_get_read_disabled_response(self, path: str) -> None:
        self._json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {
                "status": "error",
                "error_code": "LEGACY_GET_READS_DISABLED",
                "message": f"{path} no longer accepts GET; use POST JSON body or set {LEGACY_GET_READS_ENV}=1 explicitly",
            },
            headers={"Allow": "POST"},
        )

    def _frame_result_from_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        ctx = _resolve_ui_context(
            root=Path(str(payload.get("root") or ".")).resolve(),
            runtime_env_raw=payload.get("env"),
            manifest_raw=payload.get("manifest"),
            artifact_root_raw=payload.get("artifact_root"),
            sandbox_raw=payload.get("sandbox"),
            workflow=str(payload.get("workflow") or "dsp"),
            template_version=str(payload.get("template_version") or "v1"),
            rule_version=str(payload.get("rule_version") or "v1"),
        )
        row_limit_raw = payload.get("row_limit")
        return collect_workflow_frame(
            ctx,
            main_tab=str(payload.get("main_tab") or "").strip(),
            period_week_start=str(payload.get("period_week_start") or "").strip() or None,
            period_week_end=str(payload.get("period_week_end") or "").strip() or None,
            row_limit=int(str(row_limit_raw) if row_limit_raw not in (None, "") else "0"),
        )

    def _status_result_from_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        ctx = _resolve_ui_context(
            root=Path(str(payload.get("root") or ".")).resolve(),
            runtime_env_raw=payload.get("env"),
            manifest_raw=payload.get("manifest"),
            artifact_root_raw=payload.get("artifact_root"),
            sandbox_raw=payload.get("sandbox"),
            workflow=str(payload.get("workflow") or "dsp"),
            template_version=str(payload.get("template_version") or "v1"),
            rule_version=str(payload.get("rule_version") or "v1"),
        )
        return collect_runtime_status(ctx)

    def _ssp_media_demand_result_from_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        ctx = _resolve_ui_context(
            root=Path(str(payload.get("root") or ".")).resolve(),
            runtime_env_raw=payload.get("env"),
            manifest_raw=payload.get("manifest"),
            artifact_root_raw=payload.get("artifact_root"),
            sandbox_raw=payload.get("sandbox"),
            workflow="ssp",
            template_version=str(payload.get("template_version") or "v1"),
            rule_version=str(payload.get("rule_version") or "v1"),
        )
        return collect_ssp_media_demand_view(
            ctx,
            category=str(payload.get("category") or ""),
            source=str(payload.get("source") or "__all__"),
            start_date=str(payload.get("period_week_start") or ""),
            end_date=str(payload.get("period_week_end") or ""),
            scope_mode=str(payload.get("scope_mode") or "all"),
            day_limit=int(str(payload.get("day_limit") or "7")),
            threshold=float(str(payload.get("threshold") or "100")),
            only_unmet=str(payload.get("only_unmet") or "0").lower() in {"1", "true", "yes", "on"},
        )

    def _resolve_download_artifact(self, *, ctx: UiContext, artifact_path_raw: str) -> Path:
        candidate = Path(artifact_path_raw)
        resolved = (ctx.root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
        artifact_root_resolved = ctx.artifact_root.resolve()
        try:
            resolved.relative_to(artifact_root_resolved)
        except ValueError as exc:
            raise PermissionError("artifact_path out of artifact_root scope") from exc
        if not resolved.exists() or not resolved.is_file():
            raise FileNotFoundError(f"artifact not found: {resolved}")
        if resolved.suffix.lower() != ".xlsx":
            raise ValueError("download only supports .xlsx artifact")
        return resolved

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            return
        if path.startswith("/api/export/download"):
            params = parse_qs(parsed.query)
            try:
                root = Path(str(params.get("root", ["."])[0])).resolve()
                ctx = _resolve_ui_context(
                    root=root,
                    runtime_env_raw=params.get("env", [""])[0],
                    manifest_raw=params.get("manifest", [""])[0],
                    artifact_root_raw=str(params.get("artifact_root", [""])[0]),
                    sandbox_raw=params.get("sandbox", [""])[0],
                    workflow=str(params.get("workflow", ["dsp"])[0]),
                    template_version=str(params.get("template_version", ["v1"])[0]),
                    rule_version=str(params.get("rule_version", ["v1"])[0]),
                )
                artifact_path_raw = str(params.get("artifact_path", [""])[0]).strip()
                if not artifact_path_raw:
                    raise ValueError("artifact_path required")
                artifact_path = self._resolve_download_artifact(ctx=ctx, artifact_path_raw=artifact_path_raw)
                self._file_response(artifact_path, as_attachment=True)
            except Exception as exc:
                self._json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "status": "error",
                        "error_code": "DOWNLOAD_FAILED",
                        "message": str(exc),
                    },
                )
            return
        if path.startswith("/api/status"):
            if not _legacy_get_reads_allowed():
                self._legacy_get_read_disabled_response(path)
                return
            params = parse_qs(parsed.query)
            try:
                payload = self._status_result_from_payload({
                    key: values[0] if values else ""
                    for key, values in params.items()
                })
                self._json(HTTPStatus.OK, {"status": "ok", "result": payload})
            except Exception as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"status": "error", "error_code": "UI_STATUS_FAILED", "message": str(exc)})
            return
        if path.startswith("/api/frame"):
            if not _legacy_get_reads_allowed():
                self._legacy_get_read_disabled_response(path)
                return
            params = parse_qs(parsed.query)
            try:
                payload = self._frame_result_from_payload({
                    key: values[0] if values else ""
                    for key, values in params.items()
                })
                self._json(HTTPStatus.OK, {"status": "ok", "result": payload})
            except Exception as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"status": "error", "error_code": "UI_FRAME_FAILED", "message": str(exc)})
            return
        if path.startswith("/api/ssp/media-demand"):
            if not _legacy_get_reads_allowed():
                self._legacy_get_read_disabled_response(path)
                return
            params = parse_qs(parsed.query)
            try:
                payload = self._ssp_media_demand_result_from_payload({
                    key: values[0] if values else ""
                    for key, values in params.items()
                })
                self._json(HTTPStatus.OK, {"status": "ok", "result": payload})
            except Exception as exc:
                self._json(
                    HTTPStatus.BAD_REQUEST,
                    {"status": "error", "error_code": "UI_MEDIA_DEMAND_FAILED", "message": str(exc)},
                )
            return
        if path.startswith("/api/"):
            self._json(HTTPStatus.NOT_FOUND, {"status": "error", "error": "NOT_FOUND"})
            return

        if _external_auth_enabled() and _is_ad_format_performance_hub_path(path):
            if not _external_auth_session_email(self):
                self._html_response(
                    _external_auth_login_page(),
                    status=HTTPStatus.UNAUTHORIZED,
                    headers={"Cache-Control": "no-store"},
                )
                return

        alias_asset = _resolve_root_ad_format_hub_alias(path)
        if alias_asset is not None:
            self._html_response(_html_with_hub_base(alias_asset), headers={"Cache-Control": "no-store"})
            return

        asset = _resolve_frontend_asset(path)
        if asset is not None:
            self._file_response(asset)
            return
        if path == "/":
            self._html_response(_frontend_unavailable_page(), status=HTTPStatus.SERVICE_UNAVAILABLE)
            return
        self._json(HTTPStatus.NOT_FOUND, {"status": "error", "error": "NOT_FOUND"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/external-auth/request-code":
            try:
                payload = self._read_json_payload()
                result = _request_external_auth_code(payload.get("account"))
                self._json(HTTPStatus.OK, {"status": "ok", "result": result})
            except PermissionError as exc:
                self._json(HTTPStatus.FORBIDDEN, {"status": "error", "error_code": "AUTH_EMAIL_FORBIDDEN", "message": str(exc)})
            except ValueError as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"status": "error", "error_code": "AUTH_EMAIL_INVALID", "message": str(exc)})
            except Exception as exc:
                self._json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {"status": "error", "error_code": "AUTH_CODE_SEND_FAILED", "message": str(exc)},
                )
            return

        if path == "/api/external-auth/verify":
            try:
                payload = self._read_json_payload()
                token = _verify_external_auth_code(payload.get("account"), payload.get("code"))
                self._json(
                    HTTPStatus.OK,
                    {"status": "ok", "result": {"expires_in": EXTERNAL_AUTH_SESSION_TTL_SECONDS}},
                    headers={"Set-Cookie": _external_auth_cookie_header(token, self)},
                )
            except PermissionError as exc:
                self._json(HTTPStatus.FORBIDDEN, {"status": "error", "error_code": "AUTH_CODE_FORBIDDEN", "message": str(exc)})
            except ValueError as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"status": "error", "error_code": "AUTH_CODE_INVALID", "message": str(exc)})
            return

        if path == "/api/status":
            try:
                payload = self._status_result_from_payload(self._read_json_payload())
                self._json(HTTPStatus.OK, {"status": "ok", "result": payload})
            except Exception as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"status": "error", "error_code": "UI_STATUS_FAILED", "message": str(exc)})
            return

        if path == "/api/frame":
            try:
                payload = self._frame_result_from_payload(self._read_json_payload())
                self._json(HTTPStatus.OK, {"status": "ok", "result": payload})
            except Exception as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"status": "error", "error_code": "UI_FRAME_FAILED", "message": str(exc)})
            return

        if path == "/api/ssp/media-demand":
            try:
                payload = self._ssp_media_demand_result_from_payload(self._read_json_payload())
                self._json(HTTPStatus.OK, {"status": "ok", "result": payload})
            except Exception as exc:
                self._json(
                    HTTPStatus.BAD_REQUEST,
                    {"status": "error", "error_code": "UI_MEDIA_DEMAND_FAILED", "message": str(exc)},
                )
            return

        if path != "/api/action":
            self._json(HTTPStatus.NOT_FOUND, {"status": "error", "error": "NOT_FOUND"})
            return

        try:
            payload = self._read_json_payload()
            root = Path(str(payload.get("root") or ".")).resolve()
            action = str(payload.get("action") or "").strip()
            prepare_sandbox = action == "sandbox_prepare"
            if prepare_sandbox:
                _normalize_sandbox_id(payload.get("sandbox"))
            ctx = _resolve_ui_context(
                root=root,
                runtime_env_raw=payload.get("env"),
                manifest_raw=payload.get("manifest"),
                artifact_root_raw="" if prepare_sandbox else payload.get("artifact_root"),
                sandbox_raw="" if prepare_sandbox else payload.get("sandbox"),
                workflow=str(payload.get("workflow") or "dsp"),
                template_version=str(payload.get("template_version") or "v1"),
                rule_version=str(payload.get("rule_version") or "v1"),
            )
            result = dispatch_action(ctx, payload)
            self._json(HTTPStatus.OK, {"status": "ok", "result": result})
        except AcceptanceGateError as exc:
            self._json(
                HTTPStatus.BAD_REQUEST,
                {
                    "status": "error",
                    "error_code": "STRICT_ACCEPTANCE_GATE_FAILED",
                    "message": str(exc),
                    "details": {"reason_code": exc.reason_code, "checks": exc.checks},
                },
            )
        except SandboxBusyError as exc:
            self._json(
                HTTPStatus.CONFLICT,
                {
                    "status": "error",
                    "error_code": "SANDBOX_BUSY",
                    "message": str(exc),
                },
            )
        except Exception as exc:
            self._json(
                HTTPStatus.BAD_REQUEST,
                {
                    "status": "error",
                    "error_code": "UI_ACTION_FAILED",
                    "message": str(exc),
                },
            )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MDREP runtime UI shell")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8510, type=int)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), UiRequestHandler)
    print(f"MDREP UI shell running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
