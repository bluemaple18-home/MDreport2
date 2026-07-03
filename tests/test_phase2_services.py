from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from domain.services import CanonicalService, _monthly_report_row_ad_format
from infra.sqlite.bootstrap import bootstrap_init
from infra.sqlite.repository import SQLiteRepository
from infra.ssp_api import SSP_MONTHLY_CREATIVE_REQUEST_SIZE_IDS, SspApiSettings


class Phase2ServicesTests(unittest.TestCase):
    def _write_dsp_tab4_template(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        try:
            ws_hidden_a = wb.active
            ws_hidden_a.title = "2025年_MF_合作績效統計總表"
            ws_hidden_a.sheet_state = "hidden"
            ws_hidden_a.freeze_panes = "C1"
            ws_hidden_a["A1"] = 2025

            ws_hidden_b = wb.create_sheet("2025_外部+行政_合作績效統計總表 ")
            ws_hidden_b.sheet_state = "hidden"
            ws_hidden_b.freeze_panes = "C1"
            ws_hidden_b["A1"] = "外部經銷商"

            ws_summary = wb.create_sheet("mF投資量_總表")
            ws_summary.freeze_panes = "M1"
            ws_summary.merge_cells("A1:D1")
            ws_summary["A1"] = 2026
            ws_summary["A2"] = "DSP投資額 總計"
            for idx in range(16, 24):
                ws_summary.row_dimensions[idx].hidden = True

            ws_detail = wb.create_sheet("各經銷商明細")
            ws_detail.freeze_panes = "U1"
            ws_detail.merge_cells("A2:D2")
            ws_detail["A2"] = "全體經銷 總投資量目標 & 達成率 (含北流)"
            ws_detail["A5"] = 2026

            ws_tracking = wb.create_sheet("北流進單追蹤")
            ws_tracking["A1"] = "2026年5月份_北流進單狀態"
            ws_tracking.column_dimensions["I"].hidden = True
            ws_tracking.column_dimensions["J"].hidden = True

            wb.save(path)
        finally:
            wb.close()

    def _full_row(self, **overrides: object) -> dict:
        row = {
            "日期時間": "2026-05-01 00:00:00",
            "經銷商": "A",
            "訂單": "O1",
            "素材": "C1",
            "廣告形式": "Banner",
            "尺寸": "300x250",
            "素材樣板": "tplA",
            "執行金額": 10.0,
            "系統營收": 12.5,
            "媒體費用": 8.0,
            "原始經銷商": "A",
            "原始廣告形式": "Banner",
            "最終經銷商": "A1",
            "規則命中_經銷商": "r1",
            "最終來源_經銷商": "rule",
            "分類層級B": "B1",
            "分類層級C": "C1",
            "分類層級D": "D1",
            "最終廣告形式": "Banner",
            "規則命中_廣告形式": "r2",
            "最終來源_廣告形式": "rule",
        }
        row.update(overrides)
        return row

    def _setup_project(self, root: Path) -> SQLiteRepository:
        (root / "migrations").mkdir(parents=True, exist_ok=True)
        (root / "templates").mkdir(parents=True, exist_ok=True)
        (root / "contracts").mkdir(parents=True, exist_ok=True)
        src = Path(__file__).resolve().parents[1]
        (root / "migrations" / "0001_initial.sql").write_text((src / "migrations" / "0001_initial.sql").read_text(encoding="utf-8"), encoding="utf-8")
        (root / "templates" / "template_registry.seed.json").write_text((src / "templates" / "template_registry.seed.json").read_text(encoding="utf-8"), encoding="utf-8")
        (root / "templates" / "ruleset.seed.json").write_text((src / "templates" / "ruleset.seed.json").read_text(encoding="utf-8"), encoding="utf-8")
        self._write_dsp_tab4_template(root / "templates" / "dsp_tab4_template.xlsx")
        (root / "contracts" / "fields_contract.json").write_text((src / "contracts" / "fields_contract.json").read_text(encoding="utf-8"), encoding="utf-8")
        (root / "bootstrap.manifest.json").write_text((src / "bootstrap.manifest.json").read_text(encoding="utf-8"), encoding="utf-8")

        result = bootstrap_init(root)
        return SQLiteRepository(Path(result["db_path"]), project_root=root)

    def test_save_modify_export_and_traceability(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)

            with repo.connect() as conn:
                self.assertEqual(
                    conn.execute("SELECT COUNT(1) FROM rule_bindings WHERE workflow='dsp'").fetchone()[0],
                    1,
                )

            save_out = svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )
            self.assertTrue(save_out["run_id"].startswith("run-"))

            mod_out = svc.modify(
                workflow="dsp",
                updates=[{"row_order": 0, "column": "最終經銷商", "value": "A2"}],
                template_version="v1",
                rule_version="v1",
            )
            self.assertEqual(mod_out["changed_count"], 1)
            self.assertEqual(mod_out["adjustment_count"], 1)

            artifact_root = Path(td) / "artifacts"
            export_out = svc.export(
                workflow="dsp",
                artifact_root=artifact_root,
                template_version="v1",
                rule_version="v1",
            )
            self.assertTrue(Path(export_out["artifact_path"]).exists())
            self.assertTrue(str(export_out["artifact_path"]).endswith(".xlsx"))
            self.assertTrue(
                Path(export_out["artifact_path"]).name.startswith("2026 DSP投資量報表_")
            )
            wb = load_workbook(Path(export_out["artifact_path"]), data_only=True)
            expected_sheetnames = [
                "2025年_MF_合作績效統計總表",
                "2025_外部+行政_合作績效統計總表 ",
                "mF投資量_總表",
                "各經銷商明細",
                "北流進單追蹤",
            ]
            self.assertEqual(wb.sheetnames, expected_sheetnames)
            self.assertEqual(wb["2025年_MF_合作績效統計總表"].sheet_state, "hidden")
            self.assertEqual(wb["2025_外部+行政_合作績效統計總表 "].sheet_state, "hidden")
            self.assertEqual(wb["mF投資量_總表"].sheet_state, "visible")
            self.assertEqual(wb["各經銷商明細"].sheet_state, "visible")
            self.assertEqual(wb["北流進單追蹤"].sheet_state, "visible")
            self.assertEqual(wb["mF投資量_總表"].freeze_panes, "M1")
            self.assertEqual(wb["各經銷商明細"].freeze_panes, "U1")
            self.assertTrue(bool(wb["北流進單追蹤"].column_dimensions["I"].hidden))
            self.assertTrue(bool(wb["北流進單追蹤"].column_dimensions["J"].hidden))
            wb.close()

            conn = sqlite3.connect(str(repo.db_path))
            try:
                rows = conn.execute(
                    "SELECT run_type, source_db_hash, canonical_token, template_version, rule_version, artifact_checksum, detail_json FROM run_log ORDER BY created_at ASC"
                ).fetchall()
                self.assertEqual(len(rows), 3)
                export_detail: dict[str, object] | None = None
                for run_type, source_db_hash, canonical_token, template_version, rule_version, artifact_checksum, detail_json in rows:
                    self.assertIn(run_type, {"save", "modify", "export"})
                    self.assertTrue(str(source_db_hash))
                    self.assertTrue(str(canonical_token))
                    self.assertEqual(template_version, "v1")
                    self.assertEqual(rule_version, "v1")
                    detail = json.loads(detail_json)
                    self.assertEqual(detail["template_id"], "dsp-default")
                    self.assertEqual(detail["mapping_version"], "v1")
                    self.assertEqual(detail["rule_hash"], "bootstrap-v1")
                    if run_type == "export":
                        self.assertTrue(str(artifact_checksum))
                        self.assertTrue(str(detail["week_start"]))
                        self.assertTrue(str(detail["week_end"]))
                        export_detail = detail

                publish_rows = conn.execute(
                    "SELECT template_id, template_version, week_start, week_end, detail_json FROM publish_runs ORDER BY created_at ASC"
                ).fetchall()
                self.assertEqual(len(publish_rows), 1)
                self.assertEqual(publish_rows[0][0], "dsp-default")
                self.assertEqual(publish_rows[0][1], "v1")
                publish_week_start = str(publish_rows[0][2])
                publish_week_end = str(publish_rows[0][3])
                self.assertTrue(publish_week_start)
                self.assertTrue(publish_week_end)
                publish_detail = json.loads(publish_rows[0][4])
                self.assertEqual(publish_detail["template_id"], "dsp-default")
                self.assertEqual(publish_detail["mapping_version"], "v1")
                self.assertEqual(publish_detail["week_start"], publish_week_start)
                self.assertEqual(publish_detail["week_end"], publish_week_end)
                self.assertIsNotNone(export_detail)
                assert export_detail is not None
                self.assertEqual(str(export_detail["week_start"]), publish_week_start)
                self.assertEqual(str(export_detail["week_end"]), publish_week_end)

                adjustments = conn.execute(
                    "SELECT workflow, target_type, target_key, override_value, detail_json FROM overrides_adjustments ORDER BY id ASC"
                ).fetchall()
                self.assertEqual(len(adjustments), 1)
                adj_workflow, target_type, target_key, override_value, detail_json = adjustments[0]
                self.assertEqual(adj_workflow, "dsp")
                self.assertEqual(target_type, "manual_field")
                self.assertEqual(target_key, "row:0:最終經銷商")
                self.assertEqual(override_value, "A2")
                adj_detail = json.loads(detail_json)
                self.assertEqual(adj_detail["source"], "modify")
                self.assertEqual(adj_detail["row_order"], 0)
                self.assertEqual(adj_detail["column"], "最終經銷商")
                self.assertEqual(adj_detail["template_version"], "v1")
                self.assertEqual(adj_detail["rule_version"], "v1")
                self.assertEqual(adj_detail["run_id"], mod_out["run_id"])

                canonical_before = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='dsp'").fetchone()[0]

                audit_rows = conn.execute(
                    "SELECT event_type, scope, status, payload_json FROM audit_log ORDER BY id ASC"
                ).fetchall()
                service_events = [row for row in audit_rows if row[1] == "service"]
                self.assertGreaterEqual(len(service_events), 3)
                event_types = [row[0] for row in service_events]
                self.assertIn("save", event_types)
                self.assertIn("modify", event_types)
                self.assertIn("export", event_types)
                for event_type, scope, status, payload_json in service_events:
                    self.assertEqual(scope, "service")
                    self.assertEqual(status, "ok")
                    payload = json.loads(payload_json)
                    self.assertEqual(payload["workflow"], "dsp")
                    self.assertEqual(payload["template_version"], "v1")
                    self.assertEqual(payload["rule_version"], "v1")
                    self.assertTrue(str(payload["canonical_token"]))
                    if event_type == "export":
                        self.assertTrue(str(payload["artifact_checksum"]))
                        self.assertEqual(str(payload["week_start"]), publish_week_start)
                        self.assertEqual(str(payload["week_end"]), publish_week_end)
            finally:
                conn.close()

            # 刪除 artifact 不應影響 canonical。
            Path(export_out["artifact_path"]).unlink()
            conn = sqlite3.connect(str(repo.db_path))
            try:
                canonical_after = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='dsp'").fetchone()[0]
                self.assertEqual(canonical_before, canonical_after)
            finally:
                conn.close()

    def test_modify_rejects_uncontrolled_column(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )
            with self.assertRaises(ValueError):
                svc.modify(
                    workflow="dsp",
                    updates=[{"row_order": 0, "column": "經銷商", "value": "B"}],
                    template_version="v1",
                    rule_version="v1",
                )

    def test_modify_missing_row_raises_and_rolls_back(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )
            with self.assertRaises(LookupError):
                svc.modify(
                    workflow="dsp",
                    updates=[{"row_order": 9, "column": "最終經銷商", "value": "B"}],
                    template_version="v1",
                    rule_version="v1",
                )
            conn = sqlite3.connect(str(repo.db_path))
            try:
                row = conn.execute(
                    "SELECT 最終經銷商 FROM canonical_raw WHERE workflow='dsp' AND row_order=0"
                ).fetchone()
                self.assertEqual(row[0], "A1")
                run_count = conn.execute("SELECT COUNT(1) FROM run_log WHERE run_type='modify'").fetchone()[0]
                self.assertEqual(run_count, 0)
                adjustment_count = conn.execute("SELECT COUNT(1) FROM overrides_adjustments").fetchone()[0]
                self.assertEqual(adjustment_count, 0)
            finally:
                conn.close()

    def test_modify_rolls_back_when_adjustment_write_fails(self) -> None:
        class BrokenRepo(SQLiteRepository):
            def insert_override_adjustments(self, *args, **kwargs):  # type: ignore[override]
                raise RuntimeError("adjustment down")

        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )
            broken = BrokenRepo(repo.db_path, project_root=Path(td))
            broken_svc = CanonicalService(broken)
            with self.assertRaises(RuntimeError):
                broken_svc.modify(
                    workflow="dsp",
                    updates=[{"row_order": 0, "column": "最終經銷商", "value": "A2"}],
                    template_version="v1",
                    rule_version="v1",
                )
            conn = sqlite3.connect(str(repo.db_path))
            try:
                row = conn.execute(
                    "SELECT 最終經銷商 FROM canonical_raw WHERE workflow='dsp' AND row_order=0"
                ).fetchone()
                self.assertEqual(row[0], "A1")
                run_count = conn.execute("SELECT COUNT(1) FROM run_log WHERE run_type='modify'").fetchone()[0]
                self.assertEqual(run_count, 0)
                adjustment_count = conn.execute("SELECT COUNT(1) FROM overrides_adjustments").fetchone()[0]
                self.assertEqual(adjustment_count, 0)
            finally:
                conn.close()

    def test_canonical_token_changes_on_raw_state_change(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )
            with repo.connect() as conn:
                before = repo.canonical_token(conn, "dsp")
            svc.save(
                workflow="dsp",
                rows=[self._full_row(經銷商="B")],
                template_version="v1",
                rule_version="v1",
            )
            with repo.connect() as conn:
                after = repo.canonical_token(conn, "dsp")
            self.assertNotEqual(before, after)

    def test_save_rolls_back_when_run_log_fails(self) -> None:
        class BrokenRepo(SQLiteRepository):
            def insert_run_log(self, *args, **kwargs):  # type: ignore[override]
                raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            broken = BrokenRepo(repo.db_path, project_root=Path(td))
            svc = CanonicalService(broken)
            with self.assertRaises(RuntimeError):
                svc.save(
                    workflow="dsp",
                    rows=[self._full_row()],
                    template_version="v1",
                    rule_version="v1",
                )
            conn = sqlite3.connect(str(repo.db_path))
            try:
                count = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='dsp'").fetchone()[0]
                self.assertEqual(count, 0)
            finally:
                conn.close()

    def test_export_cleans_up_orphan_artifact_on_log_failure(self) -> None:
        class BrokenRepo(SQLiteRepository):
            def insert_run_log(self, *args, **kwargs):  # type: ignore[override]
                raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )

            broken = BrokenRepo(repo.db_path, project_root=Path(td))
            broken_svc = CanonicalService(broken)
            artifact_root = Path(td) / "artifacts"
            with self.assertRaises(RuntimeError):
                broken_svc.export(
                    workflow="dsp",
                    artifact_root=artifact_root,
                    template_version="v1",
                    rule_version="v1",
                )
            self.assertEqual(len(list(artifact_root.glob("*.xlsx"))), 0)

    def test_export_supports_explicit_week_period_and_validates_period(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=Path(td) / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-04-27",
                week_end="2026-05-03",
            )
            self.assertEqual(export_out["week_start"], "2026-04-27")
            self.assertEqual(export_out["week_end"], "2026-05-03")
            self.assertEqual(
                Path(export_out["artifact_path"]).name,
                "2026 DSP投資量報表_0427-0503.xlsx",
            )

            conn = sqlite3.connect(str(repo.db_path))
            try:
                publish = conn.execute(
                    "SELECT week_start, week_end FROM publish_runs WHERE run_id = ?",
                    (export_out["run_id"],),
                ).fetchone()
                self.assertIsNotNone(publish)
                assert publish is not None
                self.assertEqual(str(publish[0]), "2026-04-27")
                self.assertEqual(str(publish[1]), "2026-05-03")
            finally:
                conn.close()

            with self.assertRaises(ValueError):
                svc.export(
                    workflow="dsp",
                    artifact_root=Path(td) / "artifacts",
                    template_version="v1",
                    rule_version="v1",
                    week_start="2026-04-27",
                )
            with self.assertRaises(ValueError):
                svc.export(
                    workflow="dsp",
                    artifact_root=Path(td) / "artifacts",
                    template_version="v1",
                    rule_version="v1",
                    week_start="2026/04/27",
                    week_end="2026-05-03",
                )
            with self.assertRaises(ValueError):
                svc.export(
                    workflow="dsp",
                    artifact_root=Path(td) / "artifacts",
                    template_version="v1",
                    rule_version="v1",
                    week_start="2026-05-10",
                    week_end="2026-05-03",
                )

    def test_dsp_export_adds_only_period_rows_to_previous_week_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            baseline_root = root / "data_seed" / "dsp_weekly_baselines"
            baseline_root.mkdir(parents=True, exist_ok=True)
            baseline_path = baseline_root / "2026 DSP投資量報表_0101-0503.xlsx"

            wb = load_workbook(root / "templates" / "dsp_tab4_template.xlsx")
            try:
                ws_detail = wb["各經銷商明細"]
                ws_detail["E7"] = 50
                ws_detail["M7"] = 100
                wb.save(baseline_path)
            finally:
                wb.close()
            (baseline_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "kind": "dsp_weekly_baseline_workbooks",
                        "env": "test",
                        "files": [
                            {
                                "week_end": "2026-05-03",
                                "path": baseline_path.name,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0),
                    self._full_row(日期時間="2026-04-20 00:00:00", 執行金額=999.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-05-04",
                week_end="2026-05-10",
            )
            self.assertEqual(int(export_out["row_count"]), 1)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["E7"].value), 50.0)
                self.assertEqual(float(ws_detail["M7"].value), 125.0)
            finally:
                export_wb.close()

    def test_dsp_cross_month_export_adds_april_and_may_period_rows_to_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            baseline_root = root / "data_seed" / "dsp_weekly_baselines"
            baseline_root.mkdir(parents=True, exist_ok=True)
            baseline_path = baseline_root / "2026 DSP投資量報表_0101-0426.xlsx"

            wb = load_workbook(root / "templates" / "dsp_tab4_template.xlsx")
            try:
                ws_detail = wb["各經銷商明細"]
                ws_detail["K7"] = 50
                wb.save(baseline_path)
            finally:
                wb.close()
            (baseline_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "kind": "dsp_weekly_baseline_workbooks",
                        "env": "test",
                        "files": [
                            {
                                "week_end": "2026-04-26",
                                "path": baseline_path.name,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2026-04-30 00:00:00", 執行金額=10.0),
                    self._full_row(日期時間="2026-05-01 00:00:00", 執行金額=25.0),
                    self._full_row(日期時間="2026-04-20 00:00:00", 執行金額=999.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-04-27",
                week_end="2026-05-03",
            )
            self.assertEqual(Path(export_out["artifact_path"]).name, "2026 DSP投資量報表_0427-0503.xlsx")
            self.assertEqual(int(export_out["row_count"]), 2)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["K7"].value), 60.0)
                self.assertEqual(float(ws_detail["M7"].value), 25.0)
            finally:
                export_wb.close()

    def test_dsp_cross_month_export_splits_each_row_into_its_own_month(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            baseline_root = root / "data_seed" / "dsp_weekly_baselines"
            baseline_root.mkdir(parents=True, exist_ok=True)
            baseline_path = baseline_root / "2026 DSP投資量報表_0101-0426.xlsx"

            wb = load_workbook(root / "templates" / "dsp_tab4_template.xlsx")
            try:
                ws_detail = wb["各經銷商明細"]
                ws_detail["K7"] = 100
                ws_detail["M7"] = 200
                wb.save(baseline_path)
            finally:
                wb.close()
            (baseline_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "kind": "dsp_weekly_baseline_workbooks",
                        "env": "test",
                        "files": [
                            {
                                "week_end": "2026-04-26",
                                "path": baseline_path.name,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2026-04-27 00:00:00", 訂單="APR_A", 執行金額=10.0),
                    self._full_row(日期時間="2026-04-30 00:00:00", 訂單="APR_B", 執行金額=20.0),
                    self._full_row(日期時間="2026-05-01 00:00:00", 訂單="MAY_A", 執行金額=30.0),
                    self._full_row(日期時間="2026-05-03 00:00:00", 訂單="MAY_B", 執行金額=40.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-04-27",
                week_end="2026-05-03",
            )
            self.assertEqual(int(export_out["row_count"]), 4)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["K7"].value), 130.0)
                self.assertEqual(float(ws_detail["M7"].value), 270.0)
            finally:
                export_wb.close()

    def test_dsp_export_supports_baselines_manifest_shape(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            baseline_root = root / "data_seed" / "dsp_weekly_baselines"
            baseline_root.mkdir(parents=True, exist_ok=True)
            baseline_path = baseline_root / "2026 DSP投資量報表_0101-0503.xlsx"

            wb = load_workbook(root / "templates" / "dsp_tab4_template.xlsx")
            try:
                ws_detail = wb["各經銷商明細"]
                ws_detail["M7"] = 100
                wb.save(baseline_path)
            finally:
                wb.close()
            (baseline_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "workflow": "dsp",
                        "baselines": [
                            {
                                "week_end": "2026-05-03",
                                "file": baseline_path.name,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0)],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-05-04",
                week_end="2026-05-10",
            )

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["M7"].value), 125.0)
            finally:
                export_wb.close()

    def test_dsp_tab4_period_preview_without_baseline_keeps_year_to_date_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            rows = [
                self._full_row(日期時間="2026-04-20 00:00:00", 執行金額=50.0),
                self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0),
                self._full_row(日期時間="2026-05-11 00:00:00", 執行金額=999.0),
            ]

            summary, detail = svc.build_dsp_tab4_preview_payload_for_period(
                rows=rows,
                week_start="2026-05-04",
                week_end="2026-05-10",
                fallback_year=2026,
            )

            self.assertEqual(summary["source"], "canonical_raw")
            self.assertEqual(float(summary["monthTotals"][3]), 50.0)
            self.assertEqual(float(summary["monthTotals"][4]), 25.0)
            self.assertEqual(detail["source"], "canonical_raw")
            first_kpi = detail["kpiRows"][0]
            self.assertEqual(float(first_kpi["monthlyAmounts"][3]), 50.0)
            self.assertEqual(float(first_kpi["monthlyAmounts"][4]), 25.0)

    def test_dsp_export_without_baseline_keeps_year_to_date_template_values(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2026-04-20 00:00:00", 執行金額=50.0),
                    self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0),
                    self._full_row(日期時間="2026-05-11 00:00:00", 執行金額=999.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-05-04",
                week_end="2026-05-10",
            )
            self.assertEqual(int(export_out["row_count"]), 1)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["K7"].value), 50.0)
                self.assertEqual(float(ws_detail["M7"].value), 25.0)
            finally:
                export_wb.close()

    def test_dsp_export_without_baseline_excludes_prior_year_rows_from_ytd(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2025-01-15 00:00:00", 執行金額=999.0),
                    self._full_row(日期時間="2026-01-15 00:00:00", 執行金額=50.0),
                    self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-05-04",
                week_end="2026-05-10",
            )
            self.assertEqual(int(export_out["row_count"]), 1)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["E7"].value), 50.0)
                self.assertEqual(float(ws_detail["M7"].value), 25.0)
            finally:
                export_wb.close()

    def test_dsp_cross_month_export_without_baseline_keeps_ytd_and_counts_period_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2026-04-20 00:00:00", 執行金額=50.0),
                    self._full_row(日期時間="2026-04-30 00:00:00", 執行金額=10.0),
                    self._full_row(日期時間="2026-05-01 00:00:00", 執行金額=25.0),
                    self._full_row(日期時間="2026-05-04 00:00:00", 執行金額=999.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-04-27",
                week_end="2026-05-03",
            )
            self.assertEqual(Path(export_out["artifact_path"]).name, "2026 DSP投資量報表_0427-0503.xlsx")
            self.assertEqual(int(export_out["row_count"]), 2)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["K7"].value), 60.0)
                self.assertEqual(float(ws_detail["M7"].value), 25.0)
            finally:
                export_wb.close()

    def test_dsp_export_ignores_test_only_weekly_baselines_without_test_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            baseline_root = root / "data_seed_test" / "dsp_weekly_baselines"
            baseline_root.mkdir(parents=True, exist_ok=True)
            (baseline_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "kind": "dsp_weekly_baseline_workbooks",
                        "env": "test",
                        "files": [
                            {
                                "week_end": "2026-05-03",
                                "path": "2026 DSP投資量報表_0101-0503.xlsx",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[
                    self._full_row(日期時間="2026-04-20 00:00:00", 執行金額=50.0),
                    self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0),
                ],
                template_version="v1",
                rule_version="v1",
            )

            export_out = svc.export(
                workflow="dsp",
                artifact_root=root / "artifacts",
                template_version="v1",
                rule_version="v1",
                week_start="2026-05-04",
                week_end="2026-05-10",
            )
            self.assertEqual(int(export_out["row_count"]), 1)

            export_wb = load_workbook(Path(export_out["artifact_path"]), data_only=False)
            try:
                ws_detail = export_wb["各經銷商明細"]
                self.assertEqual(float(ws_detail["K7"].value), 50.0)
                self.assertEqual(float(ws_detail["M7"].value), 25.0)
            finally:
                export_wb.close()

    def test_dsp_export_fails_closed_when_test_weekly_baseline_manifest_is_active(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            baseline_root = root / "data_seed_test" / "dsp_weekly_baselines"
            baseline_root.mkdir(parents=True, exist_ok=True)
            (baseline_root / "manifest.json").write_text(
                json.dumps(
                    {
                        "kind": "dsp_weekly_baseline_workbooks",
                        "env": "test",
                        "files": [
                            {
                                "week_end": "2026-05-03",
                                "path": "2026 DSP投資量報表_0101-0503.xlsx",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            svc = CanonicalService(repo, feature_flags={"enable_test_hooks": True})
            svc.save(
                workflow="dsp",
                rows=[self._full_row(日期時間="2026-05-05 00:00:00", 執行金額=25.0)],
                template_version="v1",
                rule_version="v1",
            )

            with self.assertRaisesRegex(FileNotFoundError, "dsp weekly baseline workbook missing"):
                svc.export(
                    workflow="dsp",
                    artifact_root=root / "artifacts",
                    template_version="v1",
                    rule_version="v1",
                    week_start="2026-05-04",
                    week_end="2026-05-10",
                )

    def test_validate_dsp_export_request_only_gates_ui_flow(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )

            artifact_root = Path(td) / "artifacts"
            export_out = svc.export(
                workflow="dsp",
                artifact_root=artifact_root,
                template_version="v1",
                rule_version="v1",
            )
            self.assertTrue(Path(str(export_out["artifact_path"])).exists())
            self.assertEqual(str(export_out.get("delivery_snapshot_token") or ""), "")
            self.assertEqual(str(export_out.get("delivery_run_id") or ""), "")

            with self.assertRaisesRegex(PermissionError, "tab4 delivery required"):
                svc.validate_dsp_export_request(
                    workflow="dsp",
                    main_tab="dsp_tab4",
                    sub_tab="overview",
                    template_version="v1",
                    rule_version="v1",
                )

            delivered = svc.mark_tab4_delivery(
                workflow="dsp",
                main_tab="dsp_tab3",
                sub_tab="pivot",
                template_version="v1",
                rule_version="v1",
                week_start="2026-04-27",
                week_end="2026-05-03",
            )
            delivery_meta = svc.validate_dsp_export_request(
                workflow="dsp",
                main_tab="dsp_tab4",
                sub_tab="overview",
                template_version="v1",
                rule_version="v1",
                week_start="2026-04-27",
                week_end="2026-05-03",
            )
            self.assertEqual(
                delivery_meta["delivery_snapshot_token"],
                str(delivered["delivery_snapshot_token"]),
            )
            self.assertEqual(
                delivery_meta["delivery_run_id"],
                str(delivered["run_id"]),
            )
            with self.assertRaisesRegex(PermissionError, "period mismatch"):
                svc.validate_dsp_export_request(
                    workflow="dsp",
                    main_tab="dsp_tab4",
                    sub_tab="overview",
                    template_version="v1",
                    rule_version="v1",
                    week_start="2026-05-04",
                    week_end="2026-05-10",
                )

    def test_save_rejects_contract_unknown_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            bad_row = self._full_row(不存在欄位="x")
            with self.assertRaises(ValueError):
                svc.save(
                    workflow="dsp",
                    rows=[bad_row],
                    template_version="v1",
                    rule_version="v1",
                )

    def test_save_rejects_contract_type_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            with self.assertRaises(ValueError):
                svc.save(
                    workflow="dsp",
                    rows=[self._full_row(執行金額="oops")],
                    template_version="v1",
                    rule_version="v1",
                )

    def test_export_fails_when_binding_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row()],
                template_version="v1",
                rule_version="v1",
            )
            conn = sqlite3.connect(str(repo.db_path))
            try:
                conn.execute("DELETE FROM rule_bindings WHERE workflow='dsp'")
                conn.commit()
            finally:
                conn.close()
            with self.assertRaises(LookupError):
                svc.export(
                    workflow="dsp",
                    artifact_root=Path(td) / "artifacts",
                    template_version="v1",
                    rule_version="v1",
                )

    def test_save_applies_contract_defaults_for_missing_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            # 只提供部分欄位，其餘應由 fields_contract default 補齊。
            minimal = {
                "日期時間": "2026-05-01 00:00:00",
                "經銷商": "A",
                "訂單": "O1",
                "素材": "C1",
                "廣告形式": "Banner",
                "尺寸": "300x250",
                "素材樣板": "tplA",
                "執行金額": 10.0,
                "系統營收": 12.5,
                "媒體費用": 8.0,
            }
            out = svc.save(workflow="dsp", rows=[minimal], template_version="v1", rule_version="v1")
            self.assertTrue(out["run_id"].startswith("run-"))
            conn = sqlite3.connect(str(repo.db_path))
            try:
                row = conn.execute(
                    "SELECT 原始經銷商, 最終經銷商, 規則命中_經銷商 FROM canonical_raw WHERE workflow='dsp' AND row_order=0"
                ).fetchone()
                self.assertEqual(row[0], "")
                self.assertEqual(row[1], "")
                self.assertEqual(row[2], "")
            finally:
                conn.close()

    def test_contract_loads_with_nonstandard_db_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            conn = sqlite3.connect(str(repo.db_path))
            conn.close()
            custom_db = root / "runtime" / "sqlite" / "prod.sqlite"
            custom_db.parent.mkdir(parents=True, exist_ok=True)
            src_conn = sqlite3.connect(str(repo.db_path))
            dst_conn = sqlite3.connect(str(custom_db))
            try:
                src_conn.backup(dst_conn)
            finally:
                src_conn.close()
                dst_conn.close()
            custom_repo = SQLiteRepository(custom_db, project_root=root)
            svc = CanonicalService(custom_repo)
            out = svc.save(workflow="dsp", rows=[self._full_row()], template_version="v1", rule_version="v1")
            self.assertTrue(out["run_id"].startswith("run-"))

    def test_repository_requires_explicit_contract_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            with self.assertRaises(ValueError):
                SQLiteRepository(repo.db_path)

    def test_canonical_schema_matches_field_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            conn = sqlite3.connect(str(repo.db_path))
            try:
                schema_columns = [
                    str(row[1])
                    for row in conn.execute("PRAGMA table_info(canonical_raw)").fetchall()
                ]
            finally:
                conn.close()
            canonical_columns = [
                col for col in schema_columns if col not in {"id", "workflow", "row_order", "updated_at"}
            ]
            self.assertEqual(canonical_columns, repo.field_contract.field_names)

    def test_ssp_save_modify_export_and_traceability_parity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)

            save_out = svc.save(
                workflow="ssp",
                rows=[self._full_row(經銷商="SSP_A", 最終經銷商="SSP_A1")],
                template_version="v1",
                rule_version="v1",
            )
            self.assertTrue(save_out["run_id"].startswith("run-"))

            mod_out = svc.modify(
                workflow="ssp",
                updates=[{"row_order": 0, "column": "最終經銷商", "value": "SSP_A2"}],
                template_version="v1",
                rule_version="v1",
            )
            self.assertEqual(mod_out["changed_count"], 1)
            self.assertEqual(mod_out["adjustment_count"], 1)

            artifact_root = Path(td) / "artifacts"
            export_out = svc.export(
                workflow="ssp",
                artifact_root=artifact_root,
                template_version="v1",
                rule_version="v1",
            )
            self.assertTrue(Path(export_out["artifact_path"]).exists())
            self.assertTrue(str(export_out["artifact_path"]).endswith(".xlsx"))
            wb = load_workbook(Path(export_out["artifact_path"]), data_only=True)
            try:
                ws_data = wb["canonical_data"]
                headers = [cell.value for cell in ws_data[1]]
                first_row = dict(zip(headers, [cell.value for cell in ws_data[2]]))
                self.assertEqual(first_row["最終經銷商"], "SSP_A2")
                ws_meta = wb["metadata"]
                meta = {str(r[0]): str(r[1]) for r in ws_meta.iter_rows(min_row=2, values_only=True)}
                self.assertEqual(meta["workflow"], "ssp")
                self.assertEqual(meta["template_version"], "v1")
                self.assertEqual(meta["rule_version"], "v1")
            finally:
                wb.close()

            conn = sqlite3.connect(str(repo.db_path))
            try:
                run_rows = conn.execute(
                    "SELECT run_type, workflow, template_version, rule_version FROM run_log WHERE workflow='ssp' ORDER BY created_at ASC"
                ).fetchall()
                self.assertEqual(len(run_rows), 3)
                for run_type, workflow, template_version, rule_version in run_rows:
                    self.assertIn(run_type, {"save", "modify", "export"})
                    self.assertEqual(workflow, "ssp")
                    self.assertEqual(template_version, "v1")
                    self.assertEqual(rule_version, "v1")

                publish = conn.execute(
                    "SELECT template_id, template_version FROM publish_runs WHERE run_id = ?",
                    (export_out["run_id"],),
                ).fetchone()
                self.assertIsNotNone(publish)
                self.assertEqual(publish[0], "ssp-default")
                self.assertEqual(publish[1], "v1")

                evidence_count = conn.execute(
                    "SELECT COUNT(1) FROM evidence_index WHERE run_id = ?",
                    (export_out["run_id"],),
                ).fetchone()[0]
                self.assertEqual(evidence_count, 1)

                adjustment = conn.execute(
                    "SELECT workflow, target_key, override_value FROM overrides_adjustments WHERE workflow='ssp' ORDER BY id DESC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(adjustment)
                self.assertEqual(adjustment[0], "ssp")
                self.assertEqual(adjustment[1], "row:0:最終經銷商")
                self.assertEqual(adjustment[2], "SSP_A2")
            finally:
                conn.close()

    def test_ssp_media_save_writes_run_and_audit_log(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)

            out = svc.save_ssp_media_slots(
                runtime_env="test",
                slots=[
                    {
                        "category": "蓋板",
                        "slot_order": 0,
                        "placement_id": "M100",
                        "placement_name": "Media Slot",
                        "media_target": 1000,
                        "is_active": True,
                    }
                ],
                template_version="v1",
                rule_version="v1",
            )
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["runtime_env"], "test")
            self.assertEqual(out["row_count"], 1)
            self.assertTrue(str(out["run_id"]).startswith("run-"))

            conn = sqlite3.connect(str(repo.db_path))
            try:
                run = conn.execute(
                    """
                    SELECT run_type, workflow, template_version, rule_version, detail_json
                    FROM run_log
                    WHERE run_id = ?
                    """,
                    (out["run_id"],),
                ).fetchone()
                self.assertIsNotNone(run)
                assert run is not None
                self.assertEqual(run[0], "ssp_media_save")
                self.assertEqual(run[1], "ssp")
                self.assertEqual(run[2], "v1")
                self.assertEqual(run[3], "v1")
                detail = json.loads(str(run[4]))
                self.assertEqual(str(detail.get("runtime_env") or ""), "test")
                self.assertEqual(int(detail.get("row_count") or 0), 1)
                self.assertTrue(str(detail.get("template_id") or ""))
                self.assertTrue(str(detail.get("mapping_version") or ""))
                self.assertTrue(str(detail.get("rule_hash") or ""))

                audit = conn.execute(
                    """
                    SELECT event_type, scope, status, payload_json
                    FROM audit_log
                    WHERE event_type = 'ssp_media_save'
                    ORDER BY id DESC
                    LIMIT 1
                    """
                ).fetchone()
                self.assertIsNotNone(audit)
                assert audit is not None
                self.assertEqual(audit[0], "ssp_media_save")
                self.assertEqual(audit[1], "service")
                self.assertEqual(audit[2], "ok")
                payload = json.loads(str(audit[3]))
                self.assertEqual(str(payload.get("workflow") or ""), "ssp")
                self.assertEqual(str(payload.get("run_id") or ""), out["run_id"])
                self.assertEqual(str(payload.get("template_version") or ""), "v1")
                self.assertEqual(str(payload.get("rule_version") or ""), "v1")
                self.assertEqual(str(payload.get("runtime_env") or ""), "test")
                self.assertEqual(int(payload.get("row_count") or 0), 1)
                self.assertTrue(str(payload.get("canonical_token") or ""))
            finally:
                conn.close()

    def test_ssp_export_falls_back_to_canonical_rows_when_ssp_raw_empty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)

            svc.save(
                workflow="ssp",
                rows=[self._full_row(經銷商="SSP_FALLBACK", 最終經銷商="SSP_CANONICAL")],
                template_version="v1",
                rule_version="v1",
            )

            snapshot = svc.resolve_ssp_effective_snapshot()
            self.assertEqual(snapshot["source"], "canonical_raw")
            self.assertEqual(set(snapshot["manual_fields"]), set(repo.modify_allowed_columns))

            export_out = svc.export(
                workflow="ssp",
                artifact_root=Path(td) / "artifacts",
                template_version="v1",
                rule_version="v1",
            )

            wb = load_workbook(Path(export_out["artifact_path"]), data_only=True)
            try:
                ws_data = wb["canonical_data"]
                headers = [cell.value for cell in ws_data[1]]
                first_row = dict(zip(headers, [cell.value for cell in ws_data[2]]))
                self.assertEqual(headers, repo.canonical_columns)
                self.assertEqual(first_row["經銷商"], "SSP_FALLBACK")
                self.assertEqual(first_row["最終經銷商"], "SSP_CANONICAL")
            finally:
                wb.close()

    def test_fetch_ssp_api_replaces_only_ssp_runtime_rows_and_preserves_dsp(self) -> None:
        class _FakeSspApiClient:
            def __init__(self, settings: SspApiSettings) -> None:
                self.settings = settings

            def fetch_report_bundle_with_padding(self, *, start_day: str, end_day: str, pb: int = 0) -> dict[str, object]:
                if start_day != "2026-05-10" or end_day != "2026-05-11":
                    raise AssertionError("SSP API fetch range should be preserved")
                if pb not in {0, 1}:
                    raise AssertionError("SSP API fetch should use pb=0 and pb=1")
                return {
                    "auth": {
                        "service_id": self.settings.service_id,
                        "user": {"id": 2072, "email": "ssp@example.com"},
                    },
                    "login": {"id": 2072, "email": "ssp@example.com"},
                    "report_id": 102,
                    "report_ids": [101, 102],
                    "records_total": 2,
                    "chunk_mode": "daily",
                    "chunk_days": 2,
                    "daily": [
                        {"date": "2026-05-10", "report_id": 101, "row_count": 1, "records_total": 1},
                        {"date": "2026-05-11", "report_id": 102, "row_count": 1, "records_total": 1},
                    ],
                    "sum_row": {"request": 30, "impress": 300, "click": 20},
                    "rows": [
                        {
                            "data_time": "2026-05-10 00:00:00",
                            "zone_id": "1001",
                            "zoneName": "SSP Slot A",
                            "supplier_id": "11",
                            "supplierName": "Supplier A",
                            "site_id": "21",
                            "siteName": "Site A",
                            "request": "10",
                            "impress": "100",
                            "click": "5",
                            "profit": "1.5",
                            "advertiser_mu": "3.0",
                        },
                        {
                            "data_time": "2026-05-11 00:00:00",
                            "zone_id": "1002",
                            "zoneName": "SSP Slot B",
                            "supplier_id": "12",
                            "supplierName": "Supplier B",
                            "site_id": "22",
                            "siteName": "Site B",
                            "request": "20",
                            "impress": "200",
                            "click": "15",
                            "profit": "2.5",
                            "advertiser_mu": "5.0",
                        },
                    ],
                }

        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_project(Path(td))
            svc = CanonicalService(repo)
            svc.save(
                workflow="dsp",
                rows=[self._full_row(經銷商="DSP_KEEP", 最終經銷商="DSP_KEEP")],
                template_version="v1",
                rule_version="v1",
            )
            svc.save(
                workflow="ssp",
                rows=[self._full_row(經銷商="SSP_OLD", 最終經銷商="SSP_OLD")],
                template_version="v1",
                rule_version="v1",
            )

            with repo.connect() as conn:
                dsp_before = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='dsp'").fetchone()[0]
                ssp_before = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='ssp'").fetchone()[0]
            self.assertEqual(dsp_before, 1)
            self.assertEqual(ssp_before, 1)

            with patch("domain.services.SspApiClient", _FakeSspApiClient):
                out = svc.fetch_ssp_api(
                    start_day="2026-05-10",
                    end_day="2026-05-11",
                    template_version="v1",
                    rule_version="v1",
                    email="ssp@example.com",
                    password="secret",
                )

            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["row_count"], 2)
            self.assertEqual(out["records_total"], 2)
            self.assertEqual(out["excluded_padding_row_count"], 2)
            self.assertEqual(out["excluded_padding_records_total"], 2)
            self.assertEqual(out["report_ids"], [101, 102])
            self.assertEqual(out["chunk_mode"], "daily")
            self.assertEqual(out["chunk_days"], 2)
            self.assertEqual(len(out["daily"]), 2)

            with repo.connect() as conn:
                dsp_after = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='dsp'").fetchone()[0]
                ssp_after = conn.execute("SELECT COUNT(1) FROM canonical_raw WHERE workflow='ssp'").fetchone()[0]
                ssp_raw_summary = conn.execute(
                    "SELECT COUNT(1), MIN(date), MAX(date), MIN(source), MAX(source) FROM ssp_raw"
                ).fetchone()
                dsp_label = conn.execute(
                    "SELECT 最終經銷商 FROM canonical_raw WHERE workflow='dsp' AND row_order=0"
                ).fetchone()[0]
                detail_json = conn.execute(
                    "SELECT detail_json FROM run_log WHERE run_type='fetch_ssp_api' AND workflow='ssp' ORDER BY created_at DESC LIMIT 1"
                ).fetchone()[0]
                fact_scopes = conn.execute(
                    """
                    SELECT padding_scope, pb, COUNT(1)
                    FROM ssp_performance_facts
                    WHERE dataset='placement_hourly'
                    GROUP BY padding_scope, pb
                    ORDER BY padding_scope ASC
                    """
                ).fetchall()

            self.assertEqual(dsp_after, dsp_before)
            self.assertEqual(dsp_label, "DSP_KEEP")
            self.assertEqual(ssp_after, 0)
            self.assertEqual(tuple(ssp_raw_summary), (2, "2026-05-10", "2026-05-11", "ssp3_api", "ssp3_api"))
            detail = json.loads(str(detail_json))
            self.assertEqual(detail["daily"], out["daily"])
            self.assertEqual(detail["excluded_padding_row_count"], 2)
            self.assertEqual(detail["chunk_days"], 2)
            self.assertEqual(
                [(str(row[0]), int(row[1]), int(row[2])) for row in fact_scopes],
                [("excluding_padding", 1, 2), ("including_padding", 0, 2)],
            )

    def test_fetch_monthly_report_ssp_regular_api_writes_dedicated_monthly_db_and_media_cost_snapshot(self) -> None:
        class _FakeSspApiClient:
            def __init__(self, settings: SspApiSettings) -> None:
                self.settings = settings

            def fetch_monthly_zone_campaign_size_bundle(
                self,
                *,
                start_day: str,
                end_day: str,
                pb: int = 1,
                dimensions: list[dict[str, object]] | None = None,
                filters: list[dict[str, object]] | None = None,
            ) -> dict[str, object]:
                if start_day != "2026-04-01" or end_day != "2026-04-30":
                    raise AssertionError("monthly SSP fetch range should be preserved")
                if pb not in {0, 1}:
                    raise AssertionError("monthly SSP fetch should use pb=1 delivery and pb=0 request")
                if pb == 0:
                    if [item["id"] for item in dimensions or []] != [
                        "data_time",
                        "site_id",
                        "zone_id",
                        "creative_size_id",
                        "media_quality",
                    ]:
                        raise AssertionError("monthly SSP request fetch should use zone size dimensions")
                    if filters:
                        values = ((filters or [{}])[0].get("value") if filters else []) or []
                        size_ids = [int(item.get("id") or 0) for item in values if isinstance(item, dict)]
                        if tuple(size_ids) != SSP_MONTHLY_CREATIVE_REQUEST_SIZE_IDS:
                            raise AssertionError("monthly SSP creative request fetch should use Pages A size_id filter")
                else:
                    if filters:
                        raise AssertionError("monthly SSP delivery fetch should not use request size_id filter")
                is_creative_request = pb == 0 and bool(filters)
                report_id = 176100 if is_creative_request else 175981 + pb
                rows = [
                    {
                        "data_time": "2026-04",
                        "site_id": "49",
                        "siteName": "Plurk_PC",
                        "zone_id": "1001",
                        "zoneName": "Slot A",
                        "campaign_id": "C1" if pb == 1 else "",
                        "campaignName": "Campaign A" if pb == 1 else "",
                        "creative_size_id": "純蓋板 300x250" if pb == 1 else "",
                        "media_quality": "知名媒體",
                        "request": "10" if pb == 1 else ("12" if is_creative_request else "100"),
                        "impress": "100" if pb == 1 else ("12" if is_creative_request else "120"),
                        "click": "5" if pb == 1 else "0",
                        "profit": "100.25" if pb == 1 else "0",
                        "advertiser_mu": "200.50" if pb == 1 else "0",
                    },
                    {
                        "data_time": "2026-04",
                        "site_id": "50",
                        "siteName": "一般網站",
                        "zone_id": "1002",
                        "zoneName": "Slot B",
                        "campaign_id": "C2" if pb == 1 else "",
                        "campaignName": "Campaign B" if pb == 1 else "",
                        "creative_size_id": "320x480",
                        "media_quality": "一般媒體",
                        "request": "20" if pb == 1 else ("25" if is_creative_request else "200"),
                        "impress": "200" if pb == 1 else ("25" if is_creative_request else "250"),
                        "click": "10" if pb == 1 else "0",
                        "profit": "300.75" if pb == 1 else "0",
                        "advertiser_mu": "500.50" if pb == 1 else "0",
                    },
                ]
                return {
                    "auth": {
                        "service_id": self.settings.service_id,
                        "user": {"id": 2072, "email": "ssp@example.com"},
                    },
                    "login": {"id": 2072, "email": "ssp@example.com"},
                    "report_condition": {"code": "200", "data": {"id": report_id}},
                    "report_result": {"code": "200", "data": {"recordsTotal": 2}},
                    "report_id": report_id,
                    "report_ids": [report_id],
                    "records_total": 2,
                    "chunk_mode": "single",
                    "chunk_days": 30,
                    "sum_row": {"profit": "1943967.71", "advertiser_mu": "3615513.91"},
                    "rows": rows,
                }

            def fetch_monthly_country_bundle(
                self,
                *,
                start_day: str,
                end_day: str,
                pb: int = 0,
                zone_group_id: int | None = None,
            ) -> dict[str, object]:
                if start_day != "2026-04-01" or end_day != "2026-04-30":
                    raise AssertionError("monthly country fetch range should be preserved")
                if pb != 0:
                    raise AssertionError("monthly country fetch should use pb=0")
                is_child = int(zone_group_id or 0) == 117
                rows = [
                    {
                        "data_time": "2026-04",
                        "country": "Taiwan",
                        "request": "90" if is_child else "300",
                        "impress": "9" if is_child else "30",
                    },
                    {
                        "data_time": "2026-04",
                        "country": "Japan",
                        "request": "20" if is_child else "70",
                        "impress": "2" if is_child else "7",
                    },
                ]
                return {
                    "auth": {
                        "service_id": self.settings.service_id,
                        "user": {"id": 2072, "email": "ssp@example.com"},
                    },
                    "login": {"id": 2072, "email": "ssp@example.com"},
                    "report_condition": {"code": "200", "data": {"id": 175990 + int(zone_group_id or 0)}},
                    "report_result": {"code": "200", "data": {"recordsTotal": 2}},
                    "report_id": 175990 + int(zone_group_id or 0),
                    "report_ids": [175990 + int(zone_group_id or 0)],
                    "records_total": 2,
                    "chunk_mode": "single",
                    "chunk_days": 30,
                    "sum_row": {},
                    "rows": rows,
                }

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            svc = CanonicalService(repo)

            with patch("domain.services.SspApiClient", _FakeSspApiClient):
                out = svc.fetch_monthly_report_ssp_regular_api(
                    start_day="2026-04-01",
                    end_day="2026-04-30",
                    email="ssp@example.com",
                    password="secret",
                )

            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["workflow"], "monthly")
            self.assertEqual(out["report_kind"], "ssp_regular_monthly_zone_campaign_size")
            self.assertEqual(out["row_count"], 6)
            self.assertEqual(out["records_total"], 10)
            self.assertEqual(out["report_id"], 175982)
            self.assertEqual(out["delivery_row_count"], 2)
            self.assertEqual(out["request_row_count"], 2)
            self.assertEqual(out["creative_request_row_count"], 2)
            self.assertEqual(out["country_row_count"], 2)
            self.assertEqual(out["child_country_row_count"], 2)
            self.assertEqual(Path(out["monthly_report_db_path"]).resolve(), (root / "data" / "monthly_report.sqlite").resolve())

            rows = repo.read_monthly_report_rows(month="2026-04")
            self.assertEqual(len(rows), 6)
            self.assertEqual(sum(float(row["profit"] or 0.0) for row in rows), 401.0)
            self.assertEqual(sum(float(row["advertiser_mu"] or 0.0) for row in rows), 701.0)
            self.assertEqual(sum(float(row["request"] or 0.0) for row in rows), 337.0)
            self.assertEqual(sum(float(row["request_including_padding"] or 0.0) for row in rows), 337.0)
            self.assertEqual(sum(float(row["request_excluding_padding"] or 0.0) for row in rows), 30.0)
            self.assertEqual(sum(float(row["impress"] or 0.0) for row in rows), 300.0)
            self.assertEqual(sum(float(row["impress_including_padding"] or 0.0) for row in rows), 407.0)
            self.assertEqual(sum(float(row["impress_excluding_padding"] or 0.0) for row in rows), 300.0)
            request_summary_rows = [row for row in rows if ":pb0_request" in str(row.get("source") or "")]
            creative_request_rows = [row for row in rows if ":pb0_creative_request" in str(row.get("source") or "")]
            self.assertEqual(sum(float(row["request"] or 0.0) for row in request_summary_rows), 300.0)
            self.assertEqual(sum(float(row["request"] or 0.0) for row in creative_request_rows), 37.0)
            c1_delivery_row = next(row for row in rows if str(row.get("campaign_id") or "") == "C1")
            self.assertEqual(c1_delivery_row["site_id"], 49)
            self.assertEqual(c1_delivery_row["site_name"], "Plurk_PC")
            self.assertEqual(c1_delivery_row["media_quality"], "知名媒體")
            self.assertEqual(str(c1_delivery_row["ad_format"]), "創意廣告")

            snapshot = svc.build_monthly_media_cost_analysis(month="2026-04")
            self.assertEqual(snapshot["status"], "ok")
            self.assertEqual(snapshot["chartKey"], "media_cost_analysis")
            self.assertEqual(snapshot["rowCount"], 4)
            self.assertEqual(snapshot["sourceRunId"], out["run_id"])
            self.assertEqual(snapshot["metrics"]["mediaCost"], 401.0)
            self.assertEqual(snapshot["metrics"]["totalInvestment"], 0.0)
            self.assertEqual(snapshot["metrics"]["fallbackInvestment"], 701.0)
            self.assertEqual(snapshot["metrics"]["grossProfit"], 0.0)
            self.assertEqual(snapshot["metrics"]["mediaCostRate"], 0.0)

            dimension_snapshot = svc.build_monthly_dimension_summary(month="2026-04", limit=1)
            self.assertEqual(dimension_snapshot["status"], "ok")
            self.assertEqual(dimension_snapshot["chartKey"], "monthly_dimension_summary")
            self.assertEqual(dimension_snapshot["rowCount"], 4)
            self.assertEqual(len(dimension_snapshot["topZones"]), 1)
            self.assertEqual(len(dimension_snapshot["topCampaigns"]), 1)
            self.assertEqual(dimension_snapshot["topCampaigns"][0]["campaign_id"], "C2")
            self.assertEqual(dimension_snapshot["topCampaigns"][0]["request"], 0.0)
            self.assertEqual(dimension_snapshot["adFormats"][0]["ad_format"], "一般廣告")
            self.assertEqual(dimension_snapshot["adFormats"][1]["ad_format"], "創意廣告")

            north_flow_size = {
                "creative_size_id": "(231)2048 x 2560 橫幅",
                "zone_name": "一般版位",
                "campaign_name": "一般訂單",
                "dsp_ecpm": 6000,
            }
            north_flow_keyword_only = {
                "creative_size_id": "",
                "zone_name": "北流1+2樓",
                "campaign_name": "北流DOOH",
                "dsp_ecpm": 6000,
            }
            ssp_material_video = {
                "creative_size_id": "影音廣告",
                "ad_format": "影音摩天",
                "ad_format_rule": "table:material:176",
                "dsp_ecpm": 6000,
            }
            ssp_material_video_creative_cpm = {
                "creative_size_id": "影音廣告",
                "ad_format": "影音摩天",
                "ad_format_rule": "table:material:176",
                "dsp_ecpm": 100,
            }
            ssp_material_video_preroll_raw = {
                "creative_size_id": "VAST3.0",
                "ad_format": "preroll",
                "ad_format_rule": "table:material:206",
                "dsp_ecpm": 6000,
            }
            ssp_weird_ratio_video = {
                "creative_size_id": "(179)32:9 影音廣告",
                "ad_format": "影音摩天",
                "ad_format_rule": "table:material:179",
                "dsp_ecpm": 10,
            }
            ssp_keyword_only_video = {
                "creative_size_id": "",
                "ad_format": "影音摩天",
                "ad_format_rule": "rule:video_keyword",
                "dsp_ecpm": 6000,
            }
            self.assertEqual(_monthly_report_row_ad_format(north_flow_size), "DOOH北流")
            self.assertEqual(_monthly_report_row_ad_format(north_flow_keyword_only), "一般廣告")
            self.assertEqual(_monthly_report_row_ad_format(ssp_material_video), "影音摩天")
            self.assertEqual(_monthly_report_row_ad_format(ssp_material_video_creative_cpm), "創意廣告")
            self.assertEqual(_monthly_report_row_ad_format(ssp_material_video_preroll_raw), "影音摩天")
            self.assertEqual(_monthly_report_row_ad_format(ssp_weird_ratio_video), "DOOH北流")
            self.assertEqual(_monthly_report_row_ad_format(ssp_keyword_only_video), "一般廣告")

            zone_group_csv = root / "child_zones.csv"
            zone_group_csv.write_text("1001\n1001\n9999\n", encoding="utf-8")
            zone_group = svc.import_monthly_zone_group_csv(
                csv_path=zone_group_csv,
                group_id=117,
                group_name="子聯播網",
            )
            self.assertEqual(zone_group["status"], "ok")
            self.assertEqual(zone_group["input_row_count"], 3)
            self.assertEqual(zone_group["duplicate_count"], 1)
            self.assertEqual(zone_group["zone_count"], 2)
            self.assertEqual(zone_group["matched_zone_count"], 1)

            charts_snapshot = svc.build_monthly_charts_snapshot(months=["2026-04"], limit=1)
            monthly_metric = charts_snapshot["monthly"][0]
            self.assertEqual(charts_snapshot["networkGroup"]["zoneCount"], 2)
            self.assertEqual(monthly_metric["impress"], 370.0)
            self.assertEqual(monthly_metric["request"], 300.0)
            self.assertAlmostEqual(float(monthly_metric["dailyImpress"]), 12.33, places=2)
            self.assertEqual(monthly_metric["trafficMetrics"]["request"], 300.0)
            self.assertEqual(monthly_metric["trafficMetrics"]["impress"], 370.0)
            self.assertEqual(monthly_metric["performanceMetrics"]["click"], 15.0)
            self.assertEqual(monthly_metric["performanceMetrics"]["advertiser_mu"], 701.0)
            self.assertAlmostEqual(float(monthly_metric["performanceMetrics"]["ctr"]), 5.0, places=4)
            self.assertAlmostEqual(float(monthly_metric["ctr"]), 5.0, places=4)
            self.assertEqual(monthly_metric["metricSources"]["traffic"], "request_pb0")
            self.assertEqual(monthly_metric["metricSources"]["performance"], "delivery_pb1")
            self.assertEqual(len(charts_snapshot["networkUsage"]), 1)
            network_usage = charts_snapshot["networkUsage"][0]
            self.assertEqual(network_usage["child"]["request"], 90.0)
            self.assertEqual(network_usage["main"]["request"], 210.0)
            self.assertAlmostEqual(float(network_usage["childRequestShare"]), 30.0, places=4)
            media_quality_mix = {
                str(row["metric"]): row
                for row in charts_snapshot["mediaQualityMix"]
                if str(row.get("month") or "") == "2026-04"
            }
            self.assertEqual(media_quality_mix["request"]["generalMedia"], 200)
            self.assertEqual(media_quality_mix["request"]["generalMediaRaw"], 200)
            self.assertEqual(media_quality_mix["request"]["knownMedia"], 100)
            self.assertEqual(media_quality_mix["request"]["generalSharePct"], 67)
            self.assertEqual(media_quality_mix["request"]["knownSharePct"], 33)
            self.assertEqual(media_quality_mix["request"]["source"], "ssp3_api:pb0_request")
            self.assertEqual(media_quality_mix["request"]["field"], "request_including_padding")
            self.assertEqual(media_quality_mix["impression"]["generalMedia"], 200)
            self.assertEqual(media_quality_mix["impression"]["knownMedia"], 100)
            self.assertEqual(media_quality_mix["impression"]["generalExcludedGroupId"], 117)
            self.assertEqual(media_quality_mix["impression"]["generalExcludedZoneCount"], 2)
            self.assertEqual(media_quality_mix["impression"]["source"], "ssp3_api")
            self.assertEqual(media_quality_mix["impression"]["field"], "impress_excluding_padding")
            traffic_creative = charts_snapshot["trafficDaily"]["creative"][0]
            self.assertEqual(traffic_creative["request"], 37.0)
            self.assertAlmostEqual(float(traffic_creative["dailyRequest"]), 1.23, places=2)
            self.assertEqual(traffic_creative["click"], 5.0)
            self.assertEqual(traffic_creative["advertiser_mu"], 200.5)
            self.assertAlmostEqual(float(traffic_creative["ctr"]), 5.0, places=4)
            self.assertAlmostEqual(float(traffic_creative["dspEcpc"]), 40.1, places=4)
            self.assertEqual(traffic_creative["trafficMetrics"]["request"], 37.0)
            self.assertEqual(traffic_creative["trafficMetrics"]["impress"], 37.0)
            self.assertEqual(traffic_creative["performanceMetrics"]["click"], 5.0)
            self.assertEqual(traffic_creative["performanceMetrics"]["advertiser_mu"], 200.5)
            self.assertEqual(traffic_creative["metricSources"]["traffic"], "creative_request_pb0")
            self.assertEqual(traffic_creative["metricSources"]["performance"], "delivery_pb1:創意廣告")
            self.assertLessEqual(traffic_creative["dailyRequest"], charts_snapshot["monthly"][0]["dailyRequest"])
            top_campaign = charts_snapshot["topCampaignsByMonth"]["2026-04"][0]
            self.assertEqual(top_campaign["campaignId"], "C2")
            self.assertEqual(top_campaign["request"], 0.0)
            self.assertTrue(network_usage["countrySource"])
            self.assertEqual(network_usage["tw"]["request"], 300.0)
            self.assertEqual(network_usage["tw"]["impress"], 30.0)
            self.assertEqual(network_usage["tw"]["dailyRequest"], 10.0)
            self.assertEqual(network_usage["tw"]["dailyImpress"], 1.0)
            self.assertEqual(network_usage["child"]["dailyRequest"], 3.0)
            self.assertEqual(network_usage["main"]["dailyRequest"], 7.0)
            charts_snapshot_cached = svc.build_monthly_charts_snapshot(months=["2026-04"], limit=1)
            self.assertEqual(charts_snapshot_cached["cacheFingerprint"], charts_snapshot["cacheFingerprint"])
            self.assertEqual(charts_snapshot_cached["mediaQualityMix"], charts_snapshot["mediaQualityMix"])

            conn = sqlite3.connect(str(repo.monthly_report_db_path))
            try:
                run_count = conn.execute("SELECT COUNT(1) FROM monthly_report_runs").fetchone()[0]
                snapshot_count = conn.execute("SELECT COUNT(1) FROM monthly_chart_snapshots").fetchone()[0]
                chart_cache_count = conn.execute(
                    "SELECT COUNT(1) FROM monthly_chart_snapshots WHERE chart_key = 'monthly_charts_snapshot'"
                ).fetchone()[0]
                zone_group_count = conn.execute("SELECT COUNT(1) FROM monthly_zone_groups WHERE group_id = 117").fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(run_count, 1)
            self.assertEqual(snapshot_count, 3)
            self.assertEqual(chart_cache_count, 1)
            self.assertEqual(zone_group_count, 2)

    def test_monthly_creative_traffic_without_delivery_performance_zeros_performance_family(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_project(root)
            svc = CanonicalService(repo)

            with repo.connect_monthly_report() as conn:
                repo.save_monthly_report_rows(
                    conn,
                    run_id="run-creative-request-only",
                    report_kind="ssp_regular_monthly_zone_campaign_size",
                    start_day="2026-04-01",
                    end_day="2026-04-30",
                    report_id=1,
                    records_total=1,
                    source="test",
                    pb=0,
                    request_payload={},
                    response_payload={},
                    sum_row={},
                    rows=[
                        {
                            "source": "test:pb0_creative_request",
                            "month": "2026-04",
                            "data_time": "2026-04",
                            "request": 37,
                            "impress": 37,
                            "impress_including_padding": 37,
                            "click": 9,
                            "profit": 123,
                            "advertiser_mu": 456,
                        }
                    ],
                )

            charts_snapshot = svc.build_monthly_charts_snapshot(months=["2026-04"], limit=1)
            traffic_creative = charts_snapshot["trafficDaily"]["creative"][0]
            self.assertEqual(traffic_creative["trafficMetrics"]["request"], 37.0)
            self.assertEqual(traffic_creative["trafficMetrics"]["impress"], 37.0)
            self.assertEqual(traffic_creative["click"], 0.0)
            self.assertEqual(traffic_creative["advertiser_mu"], 0.0)
            self.assertEqual(traffic_creative["ctr"], 0.0)
            self.assertEqual(traffic_creative["dspEcpc"], 0.0)
            self.assertEqual(traffic_creative["performanceMetrics"]["click"], 0.0)
            self.assertEqual(traffic_creative["performanceMetrics"]["advertiser_mu"], 0.0)
            self.assertEqual(traffic_creative["metricSources"]["traffic"], "creative_request_pb0")
            self.assertEqual(traffic_creative["metricSources"]["performance"], "")


if __name__ == "__main__":
    unittest.main()
