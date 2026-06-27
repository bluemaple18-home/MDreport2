from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.sync_frontend_runtime_db import main


def _init_db(path: Path, *, canonical_value: str, slot_value: str, manual_value: float, log_value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        conn.executescript(
            """
            CREATE TABLE canonical_raw (
              workflow TEXT NOT NULL DEFAULT '',
              row_order INTEGER NOT NULL DEFAULT 0,
              value TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE ssp_raw (
              row_order INTEGER NOT NULL DEFAULT 0,
              value TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE ssp_media_slots (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              value TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE monthly_p4_manual_inputs (
              month TEXT NOT NULL DEFAULT '',
              input_key TEXT NOT NULL DEFAULT '',
              input_value REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE run_log (
              run_id TEXT PRIMARY KEY,
              run_type TEXT NOT NULL DEFAULT ''
            );
            """
        )
        conn.execute("INSERT INTO canonical_raw(workflow, row_order, value) VALUES('dsp', 0, ?)", (canonical_value,))
        conn.execute("INSERT INTO ssp_raw(row_order, value) VALUES(0, ?)", (canonical_value,))
        conn.execute("INSERT INTO ssp_media_slots(value) VALUES(?)", (slot_value,))
        conn.execute(
            "INSERT INTO monthly_p4_manual_inputs(month, input_key, input_value) VALUES('2026-06', 'hb_revenue', ?)",
            (manual_value,),
        )
        conn.execute("INSERT INTO run_log(run_id, run_type) VALUES(?, 'personal')", (log_value,))
        conn.commit()


def _scalar(path: Path, sql: str) -> object:
    with sqlite3.connect(str(path)) as conn:
        return conn.execute(sql).fetchone()[0]


class SyncFrontendRuntimeDbTests(unittest.TestCase):
    def test_default_sync_refreshes_test_db_without_sandbox_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "data" / "mdrep.sqlite"
            _init_db(source, canonical_value="fresh", slot_value="source-slot", manual_value=10, log_value="source-log")

            out = main(["--root", str(root)])

            self.assertEqual(out, 0)
            self.assertEqual(_scalar(root / "data_test" / "mdrep.test.sqlite", "SELECT value FROM canonical_raw"), "fresh")
            self.assertFalse((root / "data_sandbox").exists())

    def test_sandbox_sync_is_opt_in_and_preserves_personal_tables(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "data" / "mdrep.sqlite"
            sandbox_test = root / "data_sandbox" / "matt" / "mdrep.test.sqlite"
            _init_db(source, canonical_value="fresh", slot_value="source-slot", manual_value=10, log_value="source-log")
            _init_db(sandbox_test, canonical_value="stale", slot_value="personal-slot", manual_value=99, log_value="personal-log")

            out = main(["--root", str(root), "--sandbox", "matt"])

            self.assertEqual(out, 0)
            self.assertEqual(_scalar(root / "data_test" / "mdrep.test.sqlite", "SELECT value FROM canonical_raw"), "fresh")
            self.assertEqual(_scalar(sandbox_test, "SELECT value FROM canonical_raw"), "fresh")
            self.assertEqual(_scalar(sandbox_test, "SELECT value FROM ssp_raw"), "fresh")
            self.assertEqual(_scalar(sandbox_test, "SELECT value FROM ssp_media_slots"), "personal-slot")
            self.assertEqual(_scalar(sandbox_test, "SELECT input_value FROM monthly_p4_manual_inputs"), 99)
            self.assertEqual(_scalar(sandbox_test, "SELECT run_id FROM run_log"), "personal-log")
            self.assertFalse((root / "data_sandbox" / "_baseline" / "test" / "mdrep.test.sqlite").exists())
            self.assertFalse((root / "data_sandbox" / "matt" / "mdrep.sqlite").exists())
            self.assertFalse((root / "data_sandbox" / "_baseline" / "prod" / "mdrep.sqlite").exists())

    def test_baseline_sync_is_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "data" / "mdrep.sqlite"
            _init_db(source, canonical_value="fresh", slot_value="source-slot", manual_value=10, log_value="source-log")

            out = main(["--root", str(root), "--include-baseline"])

            self.assertEqual(out, 0)
            self.assertTrue((root / "data_sandbox" / "_baseline" / "test" / "mdrep.test.sqlite").exists())

    def test_replace_mode_overwrites_personal_tables_when_explicitly_requested(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "data" / "mdrep.sqlite"
            sandbox_test = root / "data_sandbox" / "matt" / "mdrep.test.sqlite"
            _init_db(source, canonical_value="fresh", slot_value="source-slot", manual_value=10, log_value="source-log")
            _init_db(sandbox_test, canonical_value="stale", slot_value="personal-slot", manual_value=99, log_value="personal-log")

            out = main([
                "--root",
                str(root),
                "--sandbox",
                "matt",
                "--sandbox-refresh-mode",
                "replace",
            ])

            self.assertEqual(out, 0)
            self.assertEqual(_scalar(sandbox_test, "SELECT value FROM canonical_raw"), "fresh")
            self.assertEqual(_scalar(sandbox_test, "SELECT value FROM ssp_media_slots"), "source-slot")
            self.assertEqual(_scalar(sandbox_test, "SELECT input_value FROM monthly_p4_manual_inputs"), 10)

    def test_target_env_both_is_opt_in_for_prod_sandbox_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "data" / "mdrep.sqlite"
            _init_db(source, canonical_value="fresh", slot_value="source-slot", manual_value=10, log_value="source-log")

            out = main(["--root", str(root), "--sandbox", "matt", "--target-env", "both", "--include-baseline"])

            self.assertEqual(out, 0)
            self.assertTrue((root / "data_sandbox" / "matt" / "mdrep.test.sqlite").exists())
            self.assertTrue((root / "data_sandbox" / "matt" / "mdrep.sqlite").exists())
            self.assertTrue((root / "data_sandbox" / "_baseline" / "prod" / "mdrep.sqlite").exists())


if __name__ == "__main__":
    unittest.main()
