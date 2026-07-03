# Context Manifest

## Task
CARD-MDREPORT-FAMOUS-MEDIA-POPUP-REVIEW-20260703

## Branch
`codex/famous-media-list`

## Primary Files
- `<repo-root>/frontend/public/ad-format-performance-hub/index.html`

## Supporting Files
- `<repo-root>/frontend/public/multiforce-data/monthly-performance.json`
- `<repo-root>/frontend/public/multiforce-data/standalone-data.js`
- `<repo-root>/frontend/package.json`
- `<repo-root>/tests/test_monthly_performance_data.py`

## Prior Evidence Mentioned In Main Thread
- `pnpm -C frontend build` passed.
- `.venv/bin/python -m pytest tests/test_monthly_performance_data.py -q` passed in earlier popup work.
- `git diff --check` passed.
- Playwright confirmed desktop / mobile popup centering, backdrop active, body locked, close button visible, and backdrop click close.
- Playwright confirmed popup title example: `文中300x250 可投放的知名網站`.

## Non-goals
- Do not rename `media_quality`.
- Do not rebuild SSP raw data.
- Do not change monthly report flow.
- Do not commit, push, or deploy from the review card unless explicitly instructed.
