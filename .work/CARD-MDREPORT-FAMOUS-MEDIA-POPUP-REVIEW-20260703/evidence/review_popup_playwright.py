from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[3]
PAGE = ROOT / "frontend/public/ad-format-performance-hub/index.html"
EVIDENCE = ROOT / ".work/CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703/evidence"


def run_case(page, *, width: int, height: int, screenshot_name: str) -> dict:
    page.set_viewport_size({"width": width, "height": height})
    page.goto(PAGE.as_uri(), wait_until="networkidle")
    page.get_by_role("button", name="創意型").click()
    page.locator("details.famous-sites summary").first.click()
    page.wait_for_function("document.body.classList.contains('famous-sites-modal-open')")
    page.screenshot(path=str(EVIDENCE / screenshot_name), full_page=True)

    state = page.evaluate(
        """
        () => {
          const details = document.querySelector("details.famous-sites[open]");
          const popover = document.querySelector(".famous-sites-popover");
          const backdrop = document.querySelector("#famous-sites-backdrop");
          const title = popover?.querySelector(".famous-sites-popover-head strong")?.textContent?.trim() || "";
          const countText = popover?.querySelector(".famous-sites-popover-head span")?.textContent?.trim() || "";
          const items = [...(popover?.querySelectorAll(".famous-sites-item") || [])].map((el) => el.textContent.trim());
          const uniqueItems = [...new Set(items)];
          const sortedItems = [...items].sort((a, b) => a.localeCompare(b, "zh-Hant"));
          const firstItem = items[0] || "";
          const summaryRect = details?.querySelector("summary")?.getBoundingClientRect();
          const popoverRect = popover?.getBoundingClientRect();
          const backdropZ = getComputedStyle(backdrop).zIndex;
          const popoverZ = getComputedStyle(popover).zIndex;
          const summaryZ = getComputedStyle(details.querySelector("summary")).zIndex;
          const centerElement = document.elementFromPoint(window.innerWidth / 2, window.innerHeight / 2);
          const summaryElement = summaryRect
            ? document.elementFromPoint(summaryRect.left + Math.min(10, summaryRect.width / 2), summaryRect.top + Math.min(10, summaryRect.height / 2))
            : null;
          return {
            title,
            countText,
            itemCount: items.length,
            uniqueCount: uniqueItems.length,
            firstItem,
            isSorted: JSON.stringify(items) === JSON.stringify(sortedItems),
            itemsPreview: items.slice(0, 16),
            bodyLocked: document.body.classList.contains("famous-sites-modal-open"),
            backdropActive: backdrop?.classList.contains("is-active") || false,
            backdropZ,
            popoverZ,
            summaryZ,
            centerElementClass: centerElement?.className || centerElement?.tagName || "",
            summaryCoveredByBackdrop: summaryElement?.id === "famous-sites-backdrop",
            popoverRect: popoverRect ? {
              left: Math.round(popoverRect.left),
              top: Math.round(popoverRect.top),
              width: Math.round(popoverRect.width),
              height: Math.round(popoverRect.height),
            } : null,
            gridColumns: getComputedStyle(popover.querySelector(".famous-sites-grid")).gridTemplateColumns,
            gridOverflowsInsidePopover: popover.querySelector(".famous-sites-grid").scrollHeight > popover.querySelector(".famous-sites-grid").clientHeight,
          };
        }
        """
    )

    page.locator("details.famous-sites[open] .famous-sites-close").click()
    page.wait_for_function("!document.body.classList.contains('famous-sites-modal-open')")
    state["closeButtonClosed"] = page.locator("details.famous-sites[open]").count() == 0

    page.locator("details.famous-sites summary").first.click()
    page.wait_for_function("document.body.classList.contains('famous-sites-modal-open')")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.body.classList.contains('famous-sites-modal-open')")
    state["escapeClosed"] = page.locator("details.famous-sites[open]").count() == 0

    page.locator("details.famous-sites summary").first.click()
    page.wait_for_function("document.body.classList.contains('famous-sites-modal-open')")
    page.locator("#famous-sites-backdrop").click(position={"x": 4, "y": 4})
    page.wait_for_function("!document.body.classList.contains('famous-sites-modal-open')")
    state["backdropClosed"] = page.locator("details.famous-sites[open]").count() == 0

    return state


def main() -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    console_messages: list[dict] = []
    page_errors: list[str] = []
    request_failed: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.on("console", lambda msg: console_messages.append({"type": msg.type, "text": msg.text}))
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("requestfailed", lambda req: request_failed.append(f"{req.url} :: {req.failure}"))

        desktop = run_case(page, width=1440, height=1000, screenshot_name="desktop-popup.png")
        mobile = run_case(page, width=390, height=844, screenshot_name="mobile-popup.png")
        browser.close()

    result = {
        "page": str(PAGE),
        "console": console_messages,
        "pageErrors": page_errors,
        "requestFailed": request_failed,
        "desktop": desktop,
        "mobile": mobile,
    }
    (EVIDENCE / "browser-popup-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
