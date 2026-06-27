from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SCAN_ROOTS = [
    ROOT / "README.md",
    ROOT / "docs",
    ROOT / "frontend" / "README.md",
    ROOT / "frontend" / "src",
    ROOT / "frontend" / "public",
    ROOT / "frontend" / "dist",
    ROOT / "app",
    ROOT / "scripts",
]

TEXT_SUFFIXES = {
    ".css",
    ".html",
    ".js",
    ".json",
    ".md",
    ".py",
    ".sh",
    ".ts",
    ".tsx",
}

FORBIDDEN_RUNTIME_QUERY_MARKERS = [
    "/api/status?",
    "/api/frame?",
    "/api/ssp/media-demand?",
    "/?env=",
    "/?root=",
    "?root=",
    "?manifest=",
    "?workflow=",
    "?main_tab=",
    "?period_week_start=",
    "?period_preset=",
    "?row_limit=",
]

FORBIDDEN_FRONTEND_EXTERNAL_FETCH_ACTIONS = [
    "fetch_ssp_api",
    "fetch_ssp_excluding_padding_api",
    "fetch_ssp_ad_group_api",
    "fetch_dsp_api",
]


def _iter_policy_files() -> list[Path]:
    files: list[Path] = []
    for root in SCAN_ROOTS:
        if root.is_file():
            files.append(root)
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {"__pycache__", "node_modules"} for part in path.parts):
                continue
            if path.suffix.lower() in TEXT_SUFFIXES:
                files.append(path)
    return sorted(files)


def test_runtime_state_is_not_encoded_in_page_links_or_read_api_urls() -> None:
    violations: list[str] = []
    for path in _iter_policy_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for marker in FORBIDDEN_RUNTIME_QUERY_MARKERS:
            if marker in text:
                rel = path.relative_to(ROOT)
                violations.append(f"{rel}: contains {marker!r}")

    assert not violations, "Runtime state must use session storage or POST JSON body, not long GET query URLs:\n" + "\n".join(violations)


def test_frontend_cannot_trigger_company_external_fetch_actions() -> None:
    frontend_roots = [ROOT / "frontend" / "src", ROOT / "frontend" / "dist"]
    violations: list[str] = []
    for root in frontend_roots:
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for action in FORBIDDEN_FRONTEND_EXTERNAL_FETCH_ACTIONS:
                if action in text:
                    violations.append(f"{path.relative_to(ROOT)}: contains {action!r}")

    assert not violations, "Frontend must not expose actions that can call company external APIs:\n" + "\n".join(violations)
