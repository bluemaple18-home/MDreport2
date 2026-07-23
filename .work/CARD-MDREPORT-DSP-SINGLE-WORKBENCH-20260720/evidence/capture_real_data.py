from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    evidence_dir = Path(__file__).resolve().parent
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8512
    query = urlencode(
        {
            "root": str(repo_root),
            "env": "prod",
            "manifest": "bootstrap.manifest.json",
            "workflow": "dsp",
            "template_version": "v1",
            "rule_version": "v1",
            "artifact_root": "artifacts",
            "period_preset": "last_week",
            "period_week_start": "2026-07-13",
            "period_week_end": "2026-07-19",
            "main_tab": "dsp_tab4",
            "sub_tab": "overview",
        }
    )
    target = f"http://127.0.0.1:{port}/?{query}"
    console_errors: list[str] = []
    page_errors: list[str] = []
    request_failures: list[str] = []
    action_requests: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1100})
        page = context.new_page()
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("requestfailed", lambda request: request_failures.append(f"{request.method} {request.url}"))
        page.on(
            "request",
            lambda request: action_requests.append(request.post_data or "")
            if request.method == "POST" and "/api/action" in request.url
            else None,
        )

        page.goto(target, wait_until="networkidle")
        summary = page.locator("[data-testid='dsp-workbench-summary']")
        summary.wait_for(state="visible")
        page.get_by_text("報表可匯出", exact=True).wait_for(state="visible")
        summary_text = summary.inner_text()
        distributor_rows = summary.locator("tbody tr").count()
        traceback_count = page.get_by_text("Traceback", exact=False).count()
        if distributor_rows < 2:
            raise AssertionError(f"真實資料經銷商列數不足：{distributor_rows}\n{summary_text}")
        if action_requests:
            raise AssertionError(f"只讀截圖不應送出 /api/action：{action_requests}")
        if console_errors or page_errors or request_failures or traceback_count:
            raise AssertionError(
                {
                    "traceback_count": traceback_count,
                    "console_errors": console_errors,
                    "page_errors": page_errors,
                    "request_failures": request_failures,
                }
            )

        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(evidence_dir / "single-workbench-real-data-desktop.png"), full_page=True)

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(target, wait_until="networkidle")
        mobile_summary = page.locator("[data-testid='dsp-workbench-summary']")
        mobile_summary.wait_for(state="visible")
        export_box = page.locator("[data-testid='action-export']").bounding_box()
        if export_box is None or float(export_box["x"]) + float(export_box["width"]) > 390:
            raise AssertionError(f"手機匯出按鈕超出 viewport：{export_box}")
        if page.evaluate("document.documentElement.scrollWidth") > page.evaluate("document.documentElement.clientWidth") + 1:
            raise AssertionError("手機頁面產生 document 水平溢出")
        page.screenshot(path=str(evidence_dir / "single-workbench-real-data-mobile.png"), full_page=True)

        result = {
            "target": target,
            "data_source": "data/mdrep.sqlite",
            "period": "2026-07-13~2026-07-19",
            "summary_text": summary_text,
            "distributor_rows": distributor_rows,
            "listeners_registered_before_navigation": True,
            "traceback": {"status": "none_observed", "details": "頁面未顯示 Traceback"},
            "console": {"status": "passed", "details": "無 console error"},
            "network": {"status": "passed", "details": "無 requestfailed"},
            "pageerror": {"status": "none_observed", "details": "無 pageerror"},
            "action_request_count": len(action_requests),
            "user_path": {"steps": ["開啟真實 DSP 上週資料", "確認經銷商與金額", "截取桌機與手機畫面"], "outcome": "passed"},
        }
        (evidence_dir / "browser-real-data.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        context.close()
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
