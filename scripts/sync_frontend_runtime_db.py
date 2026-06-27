#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

PERSONAL_TABLES = {
    "audit_log",
    "evidence_index",
    "monthly_p4_manual_inputs",
    "monthly_p4_test_inputs",
    "monthly_p4_test_templates",
    "overrides_adjustments",
    "publish_runs",
    "run_log",
    "ssp_media_slots",
}


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _backup_db(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(source), timeout=30.0) as src, sqlite3.connect(str(target), timeout=30.0) as dst:
        src.backup(dst)


def _table_names(conn: sqlite3.Connection, schema: str = "main") -> set[str]:
    rows = conn.execute(
        f"""
        SELECT name
        FROM {_quote_ident(schema)}.sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        """
    ).fetchall()
    return {str(row[0]) for row in rows}


def _table_columns(conn: sqlite3.Connection, schema: str, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA {_quote_ident(schema)}.table_info({_quote_ident(table)})").fetchall()
    return [str(row[1]) for row in rows]


def _refresh_db_preserving_personal_tables(source: Path, target: Path) -> None:
    if not target.exists():
        _backup_db(source, target)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(target), timeout=60.0) as conn:
        conn.execute("PRAGMA foreign_keys=OFF;")
        conn.execute("ATTACH DATABASE ? AS source_db", (str(source),))
        try:
            source_tables = _table_names(conn, "source_db")
            target_tables = _table_names(conn, "main")
            refresh_tables = sorted(source_tables - PERSONAL_TABLES)
            conn.execute("BEGIN;")
            for table in refresh_tables:
                if table not in target_tables:
                    row = conn.execute(
                        """
                        SELECT sql
                        FROM source_db.sqlite_master
                        WHERE type = 'table' AND name = ?
                        """,
                        (table,),
                    ).fetchone()
                    if not row or not row[0]:
                        continue
                    conn.execute(str(row[0]))
                source_columns = _table_columns(conn, "source_db", table)
                target_columns = _table_columns(conn, "main", table)
                columns = [col for col in source_columns if col in target_columns]
                if not columns:
                    continue
                column_sql = ", ".join(_quote_ident(col) for col in columns)
                table_sql = _quote_ident(table)
                conn.execute(f"DELETE FROM main.{table_sql}")
                conn.execute(
                    f"""
                    INSERT INTO main.{table_sql} ({column_sql})
                    SELECT {column_sql}
                    FROM source_db.{table_sql}
                    """
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute("DETACH DATABASE source_db")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync live runtime DB to frontend test DBs; sandbox copies are opt-in")
    parser.add_argument("--root", default=".")
    parser.add_argument("--sandbox", action="append", default=[])
    parser.add_argument("--target-env", choices=["test", "prod", "both"], default="test")
    parser.add_argument("--sandbox-refresh-mode", choices=["preserve-personal", "replace", "skip-existing"], default="preserve-personal")
    parser.add_argument("--include-baseline", action=argparse.BooleanOptionalAction, default=False)
    return parser


def _sync_target(source: Path, target: Path, *, mode: str) -> str:
    if mode == "skip-existing" and target.exists():
        return "skipped"
    existed = target.exists()
    if mode == "replace":
        _backup_db(source, target)
        return "copied"
    _refresh_db_preserving_personal_tables(source, target)
    return "refreshed" if existed else "copied"


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = Path(args.root).resolve()
    source = root / "data" / "mdrep.sqlite"
    if not source.exists():
        raise FileNotFoundError(f"source DB not found: {source}")

    target_envs = ["test", "prod"] if args.target_env == "both" else [args.target_env]
    targets: list[tuple[Path, str]] = []
    if "test" in target_envs:
        targets.append((root / "data_test" / "mdrep.test.sqlite", "preserve-personal"))
        if args.include_baseline:
            targets.append((root / "data_sandbox" / "_baseline" / "test" / "mdrep.test.sqlite", "replace"))
    if "prod" in target_envs and args.include_baseline:
        targets.append((root / "data_sandbox" / "_baseline" / "prod" / "mdrep.sqlite", "replace"))

    for sandbox_id in args.sandbox or []:
        normalized = str(sandbox_id or "").strip()
        if normalized:
            if "test" in target_envs:
                targets.append((root / "data_sandbox" / normalized / "mdrep.test.sqlite", args.sandbox_refresh_mode))
            if "prod" in target_envs:
                targets.append((root / "data_sandbox" / normalized / "mdrep.sqlite", args.sandbox_refresh_mode))

    for target, mode in targets:
        action = _sync_target(source, target, mode=mode)
        print(f"{action} {source.relative_to(root)} -> {target.relative_to(root)} mode={mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
