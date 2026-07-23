from __future__ import annotations

import json
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

from app.ui_shell import UiContext, UiRequestHandler, collect_workflow_frame, dispatch_action
from domain.services import CanonicalService
from infra.sqlite.bootstrap import bootstrap_init
from infra.sqlite.repository import SQLiteRepository


class DspOrderAttributionTests(unittest.TestCase):
    def _setup_repo(self, root: Path) -> SQLiteRepository:
        source_root = Path(__file__).resolve().parents[1]
        (root / "migrations").mkdir(parents=True, exist_ok=True)
        (root / "templates").mkdir(parents=True, exist_ok=True)
        (root / "contracts").mkdir(parents=True, exist_ok=True)
        for relative_path in (
            "migrations/0001_initial.sql",
            "templates/template_registry.seed.json",
            "templates/ruleset.seed.json",
            "templates/dsp_tab4_template.xlsx",
            "contracts/fields_contract.json",
        ):
            source_path = source_root / relative_path
            target_path = root / relative_path
            if source_path.suffix == ".xlsx":
                target_path.write_bytes(source_path.read_bytes())
            else:
                target_path.write_text(source_path.read_text(encoding="utf-8"), encoding="utf-8")
        (root / "bootstrap.manifest.json").write_text(
            json.dumps(
                {
                    "project_id": "dsp-order-attribution-test",
                    "env": "test",
                    "db": {"path": "data/mdrep.sqlite"},
                    "schema": {"target_version": "0001"},
                    "template_registry": {"seed": "templates/template_registry.seed.json"},
                    "rule_registry": {"seed": "templates/ruleset.seed.json"},
                    "feature_flags": {},
                    "artifact_root": "artifacts",
                    "runlog_policy": {"require_checksums": True},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        result = bootstrap_init(root)
        return SQLiteRepository(Path(result["db_path"]), project_root=root)

    @staticmethod
    def _ctx(root: Path) -> UiContext:
        return UiContext(
            root=root,
            runtime_env="prod",
            manifest_rel="bootstrap.manifest.json",
            workflow="dsp",
            template_version="v1",
            rule_version="v1",
            artifact_root=(root / "artifacts").resolve(),
        )

    @staticmethod
    def _row(
        *,
        day: str,
        order_id: str = "ORDER-1",
        amount: float = 10.0,
        system_distributor: str = "經銷商 A",
    ) -> dict[str, object]:
        return {
            "日期時間": f"{day} 00:00:00",
            "經銷商": "來源 A",
            "訂單": order_id,
            "素材": "素材",
            "廣告形式": "Banner",
            "尺寸": "300x250",
            "素材樣板": "tpl",
            "執行金額": amount,
            "系統營收": amount,
            "媒體費用": 0.0,
            "原始經銷商": "來源 A",
            "原始廣告形式": "Banner",
            "最終經銷商": system_distributor,
            "規則命中_經銷商": "rule-a",
            "最終來源_經銷商": "rule",
            "分類層級B": "外部經銷商",
            "分類層級C": "經銷推廣",
            "分類層級D": "",
            "最終廣告形式": "Banner",
            "規則命中_廣告形式": "format-rule",
            "最終來源_廣告形式": "rule",
        }

    def test_assignment_applies_to_every_row_of_order_and_survives_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_repo(Path(td))
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", amount=10.0),
                        self._row(day="2026-07-02", amount=20.0),
                        self._row(
                            day="2026-07-02",
                            order_id="ORDER-2",
                            amount=5.0,
                            system_distributor="經銷商 B",
                        ),
                    ],
                )
                before_token = repo.canonical_token(conn, "dsp")
                repo.append_dsp_order_attribution_batch_in_tx(
                    conn,
                    changes=[{"order_id": "ORDER-1", "target_distributor": "經銷商 B"}],
                    reason_code="distributor_misclassified",
                    reason_text="",
                    actor_email="operator@clickforce.com.tw",
                )
                assigned_token = repo.canonical_token(conn, "dsp")
                rows = repo.read_canonical_rows_in_tx(conn, "dsp")

            order_1_rows = [row for row in rows if row["訂單"] == "ORDER-1"]
            self.assertEqual([row["最終經銷商"] for row in order_1_rows], ["經銷商 B", "經銷商 B"])
            self.assertEqual([row["系統最終經銷商"] for row in order_1_rows], ["經銷商 A", "經銷商 A"])
            self.assertTrue(all(bool(row["人工歸屬修正"]) for row in order_1_rows))
            self.assertEqual(sum(float(row["執行金額"]) for row in rows), 35.0)
            self.assertNotEqual(before_token, assigned_token)

            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", amount=10.0),
                        self._row(day="2026-07-02", amount=20.0),
                        self._row(day="2026-07-03", amount=30.0),
                    ],
                )
                refreshed_rows = repo.read_canonical_rows_in_tx(conn, "dsp")

            self.assertEqual({row["最終經銷商"] for row in refreshed_rows}, {"經銷商 B"})
            self.assertEqual(sum(float(row["執行金額"]) for row in refreshed_rows), 60.0)

    def test_exclusion_and_restore_are_append_only_and_keep_amount(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_repo(Path(td))
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", amount=25.0),
                        self._row(
                            day="2026-07-01",
                            order_id="ORDER-2",
                            amount=0.0,
                            system_distributor="經銷商 B",
                        ),
                    ],
                )
                repo.append_dsp_order_attribution_batch_in_tx(
                    conn,
                    changes=[{"order_id": "ORDER-1", "target_distributor": "經銷商 B"}],
                    reason_code="distributor_misclassified",
                    reason_text="",
                    actor_email="operator@clickforce.com.tw",
                )
                repo.append_dsp_order_attribution_batch_in_tx(
                    conn,
                    changes=[{"order_id": "ORDER-1", "target_type": "excluded"}],
                    reason_code="should_be_excluded",
                    reason_text="",
                    actor_email="operator@clickforce.com.tw",
                )
                excluded_row = repo.read_canonical_rows_in_tx(conn, "dsp")[0]
                repo.append_dsp_order_attribution_batch_in_tx(
                    conn,
                    changes=[{"order_id": "ORDER-1", "target_type": "system"}],
                    reason_code="restore",
                    reason_text="",
                    actor_email="operator@clickforce.com.tw",
                )
                restored_row = repo.read_canonical_rows_in_tx(conn, "dsp")[0]
                history = repo.read_dsp_order_attribution_history_in_tx(conn, ["ORDER-1"])

            self.assertEqual(excluded_row["歸屬狀態"], "excluded")
            self.assertEqual(float(excluded_row["執行金額"]), 25.0)
            self.assertEqual(restored_row["最終經銷商"], "經銷商 A")
            self.assertEqual(restored_row["歸屬狀態"], "system")
            self.assertFalse(bool(restored_row["人工歸屬修正"]))
            self.assertEqual([item["target_type"] for item in history], ["system", "excluded", "distributor"])

    def test_batch_rejects_unknown_target_distributor_and_other_reason_without_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_repo(Path(td))
            with repo.connect() as conn:
                repo.save_canonical_rows(conn, "dsp", [self._row(day="2026-07-01")])
                with self.assertRaisesRegex(ValueError, "既有經銷商"):
                    repo.append_dsp_order_attribution_batch_in_tx(
                        conn,
                        changes=[{"order_id": "ORDER-1", "target_distributor": "不存在"}],
                        reason_code="distributor_misclassified",
                        reason_text="",
                        actor_email="operator@clickforce.com.tw",
                    )
                with self.assertRaisesRegex(ValueError, "其他原因"):
                    repo.append_dsp_order_attribution_batch_in_tx(
                        conn,
                        changes=[{"order_id": "ORDER-1", "target_distributor": "經銷商 A"}],
                        reason_code="other",
                        reason_text="",
                        actor_email="operator@clickforce.com.tw",
                    )

    def test_service_previews_zero_sum_batch_and_confirm_refreshes_delivery_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_repo(Path(td))
            service = CanonicalService(repo)
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", amount=25.0),
                        self._row(
                            day="2026-07-01",
                            order_id="ORDER-2",
                            amount=10.0,
                            system_distributor="經銷商 B",
                        ),
                    ],
                )
            delivered = service.mark_tab4_delivery(
                workflow="dsp",
                main_tab="dsp_tab3",
                sub_tab="pivot",
                template_version="v1",
                rule_version="v1",
                week_start="2026-07-01",
                week_end="2026-07-07",
            )
            preview = service.preview_dsp_order_attribution(
                workflow="dsp",
                changes=[{"order_id": "ORDER-1", "target_distributor": "經銷商 B"}],
                reason_code="distributor_misclassified",
                reason_text="",
                actor_email="operator@clickforce.com.tw",
                week_start="2026-07-01",
                week_end="2026-07-07",
            )

            self.assertEqual(preview["current_week_total_before"], 35.0)
            self.assertEqual(preview["current_week_total_after"], 35.0)
            self.assertEqual(
                preview["impacts"],
                [
                    {"distributor": "經銷商 A", "delta": -25.0},
                    {"distributor": "經銷商 B", "delta": 25.0},
                ],
            )

            confirmed = service.confirm_dsp_order_attribution(
                workflow="dsp",
                changes=[{"order_id": "ORDER-1", "target_distributor": "經銷商 B"}],
                reason_code="distributor_misclassified",
                reason_text="",
                actor_email="operator@clickforce.com.tw",
                template_version="v1",
                rule_version="v1",
                week_start="2026-07-01",
                week_end="2026-07-07",
            )

            self.assertEqual(confirmed["changed_count"], 1)
            self.assertNotEqual(confirmed["delivery_snapshot_token"], delivered["delivery_snapshot_token"])
            self.assertTrue(confirmed["delivery_ready"])
            with repo.connect() as conn:
                rows = repo.read_canonical_rows_in_tx(conn, "dsp")
                state = repo.get_tab4_delivery_state(conn, "dsp")
            self.assertEqual(rows[0]["最終經銷商"], "經銷商 B")
            self.assertTrue(bool(state["ready"]))
            self.assertEqual(state["delivery_snapshot_token"], confirmed["delivery_snapshot_token"])

    def test_service_snapshot_lists_current_week_orders_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_repo(Path(td))
            service = CanonicalService(repo)
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", amount=25.0),
                        self._row(day="2026-06-01", amount=5.0),
                        self._row(
                            day="2026-07-01",
                            order_id="ORDER-2",
                            amount=10.0,
                            system_distributor="經銷商 B",
                        ),
                    ],
                )
                repo.append_dsp_order_attribution_batch_in_tx(
                    conn,
                    changes=[{"order_id": "ORDER-1", "target_type": "excluded"}],
                    reason_code="should_be_excluded",
                    reason_text="",
                    actor_email="operator@clickforce.com.tw",
                )

            snapshot = service.build_dsp_order_attribution_snapshot(
                week_start="2026-07-01",
                week_end="2026-07-07",
            )

            order_1 = next(item for item in snapshot["orders"] if item["order_id"] == "ORDER-1")
            self.assertEqual(order_1["current_week_amount"], 25.0)
            self.assertEqual(order_1["other_period_amount"], 5.0)
            self.assertEqual(order_1["status"], "excluded")
            self.assertEqual(snapshot["distributors"], ["經銷商 A", "經銷商 B"])
            self.assertEqual(len(snapshot["history"]), 1)

    def test_ui_action_and_frame_expose_tab4_order_attribution_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_repo(root)
            service = CanonicalService(repo)
            ctx = self._ctx(root)
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", amount=25.0),
                        self._row(
                            day="2026-07-01",
                            order_id="ORDER-2",
                            amount=10.0,
                            system_distributor="經銷商 B",
                        ),
                    ],
                )
            service.mark_tab4_delivery(
                workflow="dsp",
                main_tab="dsp_tab3",
                sub_tab="pivot",
                template_version="v1",
                rule_version="v1",
                week_start="2026-07-01",
                week_end="2026-07-07",
            )

            preview = dispatch_action(
                ctx,
                {
                    "action": "dsp_order_attribution_preview",
                    "main_tab": "dsp_tab4",
                    "sub_tab": "overview",
                    "period_week_start": "2026-07-01",
                    "period_week_end": "2026-07-07",
                    "changes": [{"order_id": "ORDER-1", "target_distributor": "經銷商 B"}],
                    "reason_code": "distributor_misclassified",
                    "actor_email": "operator@clickforce.com.tw",
                },
            )
            self.assertEqual(preview["current_week_total_before"], 35.0)

            confirmed = dispatch_action(
                ctx,
                {
                    "action": "dsp_order_attribution_confirm",
                    "main_tab": "dsp_tab4",
                    "sub_tab": "overview",
                    "period_week_start": "2026-07-01",
                    "period_week_end": "2026-07-07",
                    "changes": [{"order_id": "ORDER-1", "target_distributor": "經銷商 B"}],
                    "reason_code": "distributor_misclassified",
                    "actor_email": "operator@clickforce.com.tw",
                },
            )
            self.assertEqual(confirmed["changed_count"], 1)

            frame = collect_workflow_frame(
                ctx,
                main_tab="dsp_tab4",
                period_week_start="2026-07-01",
                period_week_end="2026-07-07",
            )
            self.assertNotIn("frame_error", frame)
            self.assertEqual(len(frame["dsp_order_attribution"]["orders"]), 2)
            self.assertIn("系統最終經銷商", frame["columns"])
            order_1_row = next(row for row in frame["rows"] if row["訂單"] == "ORDER-1")
            self.assertEqual(order_1_row["最終經銷商"], "經銷商 B")

            with self.assertRaisesRegex(ValueError, "DSP Tab4"):
                dispatch_action(
                    ctx,
                    {
                        "action": "dsp_order_attribution_preview",
                        "main_tab": "dsp_tab3",
                        "sub_tab": "pivot",
                        "period_week_start": "2026-07-01",
                        "period_week_end": "2026-07-07",
                        "changes": [{"order_id": "ORDER-1", "target_type": "system"}],
                        "reason_code": "restore",
                        "actor_email": "operator@clickforce.com.tw",
                    },
                )

    def test_tab4_preview_excludes_orders_with_excluded_final_status(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._setup_repo(Path(td))
            service = CanonicalService(repo)
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day="2026-07-01", order_id="INCLUDED", amount=25.0),
                        self._row(day="2026-07-01", order_id="EXCLUDED", amount=10.0),
                    ],
                )
                repo.append_dsp_order_attribution_batch_in_tx(
                    conn,
                    changes=[{"order_id": "EXCLUDED", "target_type": "excluded"}],
                    reason_code="should_be_excluded",
                    reason_text="",
                    actor_email="operator@clickforce.com.tw",
                )
                rows = repo.read_canonical_rows_in_tx(conn, "dsp")

            _summary, detail = service.build_dsp_tab4_preview_payload(rows=rows, fallback_year=2026)
            detail_total = sum(
                float(item["annualAmount"])
                for section in detail["sections"]
                for item in section["rows"]
            )
            self.assertEqual(detail_total, 25.0)

    def test_browser_single_weekly_workbench_and_order_attribution_flow(self) -> None:
        source_root = Path(__file__).resolve().parents[1]
        if not (source_root / "frontend" / "dist" / "index.html").exists():
            self.skipTest("frontend dist 不存在，請先 pnpm build")
        try:
            from playwright.sync_api import Error as PlaywrightError
            from playwright.sync_api import sync_playwright
        except Exception:
            self.skipTest("缺少 playwright 依賴")

        current_week_start = date.today() - timedelta(days=date.today().weekday())
        week_start = current_week_start - timedelta(days=7)
        week_end = week_start + timedelta(days=6)
        week_start_text = week_start.isoformat()
        week_end_text = week_end.isoformat()

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._setup_repo(root)
            with repo.connect() as conn:
                repo.save_canonical_rows(
                    conn,
                    "dsp",
                    [
                        self._row(day=week_start_text, order_id="ORDER-1", amount=25.0),
                        self._row(day=week_start_text, order_id="ORDER-2", amount=10.0, system_distributor="經銷商 B"),
                        *[
                            self._row(
                                day=week_start_text,
                                order_id=f"EXTRA-{index}",
                                amount=1.0,
                                system_distributor="經銷商 B",
                            )
                            for index in range(10)
                        ],
                    ],
                )

            try:
                server = ThreadingHTTPServer(("127.0.0.1", 0), UiRequestHandler)
            except PermissionError:
                self.skipTest("sandbox 禁止本地 socket bind")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address
                common_query = {
                    "root": str(root),
                    "env": "prod",
                    "manifest": "bootstrap.manifest.json",
                    "workflow": "dsp",
                    "template_version": "v1",
                    "rule_version": "v1",
                    "artifact_root": "artifacts",
                    "period_preset": "last_week",
                    "period_week_start": week_start_text,
                    "period_week_end": week_end_text,
                }
                with sync_playwright() as playwright:
                    try:
                        browser = playwright.chromium.launch(headless=True)
                    except PlaywrightError as exc:
                        self.skipTest(f"playwright browser context 無法啟動: {exc}")
                    context = browser.new_context(viewport={"width": 1440, "height": 1100})
                    page = context.new_page()
                    console_errors: list[str] = []
                    page_errors: list[str] = []
                    request_failures: list[str] = []
                    frame_payloads: list[dict[str, object]] = []
                    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
                    page.on("requestfailed", lambda request: request_failures.append(f"{request.method} {request.url}"))
                    page.on(
                        "response",
                        lambda response: frame_payloads.append(response.json())
                        if response.request.method == "POST" and "/api/frame" in response.url
                        else None,
                    )
                    try:
                        rawdata_query = urlencode({**common_query, "main_tab": "dsp_tab3", "sub_tab": "rawdata"})
                        target_url = f"http://{host}:{port}/?{rawdata_query}"
                        page.goto(target_url, wait_until="networkidle")
                        summary = page.locator("[data-testid='dsp-workbench-summary']")
                        summary.wait_for(state="visible")
                        page.get_by_text("報表可匯出", exact=True).wait_for(state="visible")
                        self.assertIn("45", summary.inner_text())
                        self.assertIn("12 張訂單", summary.inner_text())
                        self.assertFalse(summary.evaluate("element => element.open"))
                        self.assertFalse(summary.locator(".dsp-workbench-distributor-table").is_visible())
                        self.assertTrue(any(int(payload.get("result", {}).get("row_count", 0)) == 12 for payload in frame_payloads))
                        self.assertEqual(page.get_by_text("Tab3", exact=True).count(), 0)
                        self.assertEqual(page.get_by_text("Tab4", exact=True).count(), 0)
                        self.assertEqual(page.get_by_text("資料核對", exact=True).count(), 0)
                        self.assertEqual(page.get_by_text("聚合確認", exact=True).count(), 0)
                        self.assertTrue(page.locator("[data-testid='action-export']").is_enabled())
                        aggregate_overview = page.get_by_text("查看聚合與報表總覽", exact=True).locator("xpath=..")
                        self.assertTrue(aggregate_overview.evaluate("element => element.parentElement.open"))
                        summary.locator("summary").click()
                        self.assertTrue(summary.locator(".dsp-workbench-distributor-table").is_visible())
                        summary.locator("summary").click()
                        self.assertEqual(page.get_by_text("查看原始訂單", exact=True).count(), 0)

                        page.locator("[data-testid='dsp-order-attribution']").wait_for(state="visible")
                        evidence_box = page.locator(".dsp-workbench-evidence").bounding_box()
                        summary_box = page.locator("[data-testid='dsp-workbench-summary']").bounding_box()
                        attribution_box = page.locator("[data-testid='dsp-order-attribution']").bounding_box()
                        self.assertIsNotNone(evidence_box)
                        self.assertIsNotNone(summary_box)
                        self.assertIsNotNone(attribution_box)
                        self.assertLess(float(evidence_box["y"]), float(summary_box["y"]))
                        self.assertLess(float(summary_box["y"]), float(attribution_box["y"]))
                        order_search = page.locator("[data-testid='attribution-order-search']")
                        order_search.fill("ORDER-1")
                        self.assertIn("顯示 1 / 12 張", page.locator(".dsp-attribution-filter-meta").inner_text())
                        self.assertEqual(page.locator(".dsp-attribution-group").count(), 1)
                        self.assertTrue(page.locator(".dsp-attribution-group").evaluate("element => element.open"))
                        self.assertTrue(page.get_by_text("ORDER-1", exact=True).is_visible())
                        order_search.fill("")
                        self.assertIn("顯示 12 / 12 張", page.locator(".dsp-attribution-filter-meta").inner_text())
                        self.assertFalse(summary.evaluate("element => element.open"))

                        first_attribution_group = page.locator(".dsp-attribution-group").first
                        first_attribution_summary = first_attribution_group.locator("summary")
                        compact_summary_style = first_attribution_summary.evaluate(
                            "element => ({fontSize: getComputedStyle(element).fontSize, height: element.getBoundingClientRect().height})"
                        )
                        self.assertEqual(compact_summary_style["fontSize"], "14px")
                        self.assertLessEqual(float(compact_summary_style["height"]), 36.5)
                        reason_text_height = page.locator("[data-testid='attribution-reason-text']").evaluate(
                            "element => element.getBoundingClientRect().height"
                        )
                        self.assertLessEqual(float(reason_text_height), 64.5)
                        first_attribution_summary.click()
                        scroll_style = first_attribution_group.locator(".dsp-attribution-table-wrap").evaluate(
                            "element => ({overflowY: getComputedStyle(element).overflowY, maxHeight: getComputedStyle(element).maxHeight})"
                        )
                        self.assertEqual(scroll_style["overflowY"], "auto")
                        self.assertEqual(scroll_style["maxHeight"], "420px")
                        self.assertTrue(first_attribution_group.get_by_text("區間外金額", exact=True).is_visible())
                        self.assertEqual(page.get_by_text("其他期金額", exact=True).count(), 0)
                        page.get_by_label("選取訂單 ORDER-1").check()
                        page.locator("[data-testid='attribution-target']").select_option(label="經銷商 B")
                        page.locator("[data-testid='attribution-reason']").select_option("distributor_misclassified")
                        page.locator("[data-testid='attribution-preview']").click()
                        preview = page.locator("[data-testid='attribution-preview-result']")
                        preview.wait_for(state="visible")
                        self.assertIn("45 → 45", preview.inner_text())
                        self.assertIn("經銷商 A -25", preview.inner_text())
                        self.assertIn("經銷商 B +25", preview.inner_text())

                        page.locator("[data-testid='attribution-confirm']").click()
                        page.get_by_text("修正歷程（1）").wait_for(state="visible")
                        self.assertIn("45", page.locator("[data-testid='dsp-workbench-summary']").inner_text())
                        page.evaluate("window.scrollTo(0, 0)")
                        page.screenshot(
                            path=str(source_root / ".work/CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720/evidence/single-workbench-desktop.png"),
                            full_page=True,
                        )
                        page.set_viewport_size({"width": 390, "height": 844})
                        page.goto(target_url, wait_until="networkidle")
                        self.assertTrue(page.locator("[data-testid='dsp-order-attribution']").is_visible())
                        export_box = page.locator("[data-testid='action-export']").bounding_box()
                        self.assertIsNotNone(export_box)
                        layout_widths = page.locator("[data-testid='action-export']").evaluate(
                            "element => Array.from(function* () { let node = element; while (node) { yield {tag: node.tagName, className: node.className, clientWidth: node.clientWidth, scrollWidth: node.scrollWidth, rect: node.getBoundingClientRect().toJSON()}; node = node.parentElement; } }())"
                        )
                        self.assertLessEqual(float(export_box["x"]) + float(export_box["width"]), 390.0, layout_widths)
                        self.assertLessEqual(
                            page.evaluate("document.documentElement.scrollWidth"),
                            page.evaluate("document.documentElement.clientWidth") + 1,
                        )
                        page.screenshot(
                            path=str(source_root / ".work/CARD-MDREPORT-DSP-SINGLE-WORKBENCH-20260720/evidence/single-workbench-mobile.png"),
                            full_page=True,
                        )
                        self.assertEqual(page_errors, [])
                        self.assertEqual(console_errors, [])
                        self.assertEqual(request_failures, [])
                    finally:
                        context.close()
                        browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

if __name__ == "__main__":
    unittest.main()
