from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.export_loop_runner_control_summary as exporter


class LoopRunnerControlExporterTests(unittest.TestCase):
    def _make_root(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        td = tempfile.TemporaryDirectory()
        root = Path(td.name)
        (root / "deploy").mkdir()
        (root / "logs" / "daily_fetch").mkdir(parents=True)
        (root / "artifacts" / "evidence").mkdir(parents=True)
        (root / "deploy" / "com.mattkuo.mdreport.ui-shell.plist").write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.mattkuo.mdreport.ui-shell</string>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><true/>
</dict></plist>
""",
            encoding="utf-8",
        )
        (root / "deploy" / "com.mattkuo.mdreport.daily-fetch.plist").write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.mattkuo.mdreport.daily-fetch</string>
<key>StartCalendarInterval</key><dict><key>Hour</key><integer>0</integer><key>Minute</key><integer>30</integer></dict>
</dict></plist>
""",
            encoding="utf-8",
        )
        (root / "logs" / "daily_fetch" / "latest.log").write_text(
            "\n".join(
                [
                    "end_date=2026-07-01",
                    "runtime_env=prod",
                    "task_count=2",
                    "status=0",
                ]
            ),
            encoding="utf-8",
        )
        (root / "artifacts" / "evidence" / "frontend_acceptance_20260701.png").write_text(
            "fake image placeholder",
            encoding="utf-8",
        )
        return td, root

    def test_parse_launchctl_output(self) -> None:
        parsed = exporter.parse_launchctl_output(
            """
            {
              "Label" = "com.mattkuo.mdreport.ui-shell";
              "PID" = 123;
              "LastExitStatus" = 0;
              "OnDemand" = false;
            }
            """
        )

        self.assertEqual(parsed["PID"], 123)
        self.assertEqual(parsed["LastExitStatus"], 0)
        self.assertFalse(parsed["OnDemand"])

    def test_build_summary_separates_ui_shell_daily_fetch_and_runner_control(self) -> None:
        td, root = self._make_root()
        calls: list[str] = []

        def fake_launchctl(label: str) -> dict[str, object]:
            calls.append(label)
            return {
                "label": label,
                "loaded": True,
                "running": label == exporter.UI_LABEL,
                "pid": 100 if label == exporter.UI_LABEL else None,
                "last_exit_status": 0,
                "query_status": "ok",
            }

        def fake_health(_root: Path, _env: str | None, _manifest: str | None) -> dict[str, object]:
            return {
                "status": "ok",
                "runtime_env": "prod",
                "manifest": "bootstrap.manifest.json",
                "db_path": "data/mdrep.sqlite",
                "artifact_root": "artifacts",
                "reason_code": "",
            }

        with td:
            summary = exporter.build_summary(
                root=root,
                generated_at="2026-07-01T00:00:00Z",
                launchctl_reader=fake_launchctl,
                health_reader=fake_health,
            )

        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["ui_shell"]["status"], "ok")
        self.assertEqual(summary["daily_fetch"]["status"], "ok")
        self.assertFalse(summary["runner_control"]["mutations_allowed"])
        self.assertEqual(summary["runner_control"]["mode"], "read_only")
        self.assertIn(exporter.UI_LABEL, calls)
        self.assertIn(exporter.DAILY_FETCH_LABEL, calls)
        self.assertIn(exporter.CODEGRAPH_LABEL, calls)
        self.assertTrue(summary["ui_shell"]["browser_acceptance_evidence_refs"])
        self.assertEqual(
            summary["ui_shell"]["browser_acceptance_evidence_refs"][0]["path"],
            "artifacts/evidence/frontend_acceptance_20260701.png",
        )

    def test_ui_ok_requires_browser_evidence(self) -> None:
        td, root = self._make_root()

        def fake_launchctl(label: str) -> dict[str, object]:
            return {
                "label": label,
                "loaded": True,
                "running": True,
                "pid": 100,
                "last_exit_status": 0,
                "query_status": "ok",
            }

        def fake_health(_root: Path, _env: str | None, _manifest: str | None) -> dict[str, object]:
            return {"status": "ok"}

        with td:
            (root / "artifacts" / "evidence" / "frontend_acceptance_20260701.png").unlink()
            summary = exporter.build_summary(
                root=root,
                launchctl_reader=fake_launchctl,
                health_reader=fake_health,
            )

        self.assertEqual(summary["status"], "warn")
        self.assertEqual(summary["ui_shell"]["status"], "warn")
        self.assertEqual(summary["ui_shell"]["reason"], "missing_browser_ui_acceptance_evidence")

    def test_main_writes_documented_successor_artifact(self) -> None:
        td, root = self._make_root()

        def fake_build_summary(**_kwargs: object) -> dict[str, object]:
            return {
                "schema_version": "mdreport.loop_runner_control.v1",
                "status": "warn",
                "ui_shell": {"status": "warn"},
                "daily_fetch": {"status": "ok"},
                "runner_control": {"mode": "read_only", "mutations_allowed": False},
            }

        with td, patch.object(exporter, "build_summary", side_effect=fake_build_summary):
            rc = exporter.main(["--root", str(root)])
            output = root / ".work" / "office_hub" / "external" / "mdreport" / "summary.json"
            payload = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(rc, 0)
        self.assertEqual(payload["schema_version"], "mdreport.loop_runner_control.v1")
        self.assertFalse(payload["runner_control"]["mutations_allowed"])


if __name__ == "__main__":
    unittest.main()
