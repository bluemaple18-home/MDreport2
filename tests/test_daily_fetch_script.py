from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DailyFetchScriptTests(unittest.TestCase):
    def _prepare_root(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        (root / "scripts").mkdir(parents=True)
        (root / "app").mkdir()
        (root / ".venv" / "bin").mkdir(parents=True)
        shutil.copy(ROOT / "scripts" / "fetch_previous_day.sh", root / "scripts" / "fetch_previous_day.sh")
        (root / "scripts" / "detect_missing_fetch_days.py").write_text("", encoding="utf-8")
        (root / "scripts" / "sync_frontend_runtime_db.py").write_text("", encoding="utf-8")
        (root / "app" / "main.py").write_text("", encoding="utf-8")
        fake_python = root / ".venv" / "bin" / "python"
        fake_python.write_text(
            textwrap.dedent(
                """\
                #!/usr/bin/env bash
                printf '%s\\n' "$*" >> "${FAKE_PYTHON_LOG}"
                case "$1" in
                  */detect_missing_fetch_days.py)
                    exit 0
                    ;;
                  */sync_frontend_runtime_db.py)
                    exit 0
                    ;;
                  */app/main.py)
                    exit 0
                    ;;
                esac
                exit 1
                """
            ),
            encoding="utf-8",
        )
        fake_python.chmod(0o755)
        return td, root

    def _run_script(self, root: Path, *, end_date: str, extra_env: dict[str, str] | None = None) -> list[str]:
        log_path = root / "calls.log"
        env = os.environ.copy()
        env.update(
            {
                "FAKE_PYTHON_LOG": str(log_path),
                "MDREP_DAILY_FETCH_END_DATE": end_date,
                "MDREP_DAILY_FETCH_START_DATE": "2026-07-01",
                "MDREP_FRONTEND_SYNC_ENABLED": "1",
            }
        )
        env.update(extra_env or {})
        result = subprocess.run(
            ["bash", str(root / "scripts" / "fetch_previous_day.sh")],
            cwd=str(root),
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return log_path.read_text(encoding="utf-8").splitlines()

    def test_empty_sandbox_sync_does_not_fail_under_set_u(self) -> None:
        td, root = self._prepare_root()
        with td:
            calls = self._run_script(root, end_date="2026-06-29")

        self.assertTrue(any("sync_frontend_runtime_db.py" in call for call in calls))
        self.assertFalse(any("fetch-monthly-ssp-api" in call for call in calls))

    def test_configured_sandbox_sync_passes_all_mini_roles_and_baseline(self) -> None:
        td, root = self._prepare_root()
        with td:
            calls = self._run_script(
                root,
                end_date="2026-06-29",
                extra_env={
                    "MDREP_FRONTEND_SYNC_INCLUDE_BASELINE": "1",
                    "MDREP_FRONTEND_SYNC_SANDBOXES": "matt WEN Charlotte Nathan",
                },
            )

        sync_call = next(call for call in calls if "sync_frontend_runtime_db.py" in call)
        self.assertIn("--include-baseline", sync_call)
        for sandbox_id in ("matt", "WEN", "Charlotte", "Nathan"):
            self.assertIn(f"--sandbox {sandbox_id}", sync_call)

    def test_launchd_config_enables_mini_role_and_baseline_sync(self) -> None:
        with (ROOT / "deploy" / "com.mattkuo.mdreport.daily-fetch.plist").open("rb") as handle:
            config = plistlib.load(handle)

        environment = config["EnvironmentVariables"]
        self.assertEqual(environment["MDREP_FRONTEND_SYNC_INCLUDE_BASELINE"], "1")
        self.assertEqual(environment["MDREP_FRONTEND_SYNC_SANDBOXES"], "matt WEN Charlotte Nathan")

    def test_month_end_runs_monthly_workflow(self) -> None:
        td, root = self._prepare_root()
        with td:
            calls = self._run_script(root, end_date="2026-06-30")

        joined = "\n".join(calls)
        self.assertIn("fetch-monthly-ssp-api --start-day 2026-06-01 --end-day 2026-06-30", joined)
        self.assertIn("monthly-media-cost-analysis --month 2026-06", joined)
        self.assertIn("monthly-dimension-summary --month 2026-06 --limit 20", joined)


if __name__ == "__main__":
    unittest.main()
