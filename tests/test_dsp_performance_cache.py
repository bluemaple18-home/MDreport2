from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from domain.dsp_performance_cache import load_raw_rows_cache, resolve_raw_rows_bundle, write_raw_rows_cache


class DspPerformanceCacheTests(unittest.TestCase):
    def test_write_raw_rows_cache_persists_rows_without_auth_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cache_path = Path(tmp_dir) / "raw.json"
            write_raw_rows_cache(
                {
                    "auth": {"token": "secret-token", "user": {"email": "private@example.com"}},
                    "records_total": 1,
                    "job_ids": ["job-1"],
                    "chunk_mode": "single",
                    "chunk_days": 1,
                    "rows": [
                        {
                            "data_time": "2026-05-01",
                            "creative_id": "(1)素材",
                            "size_id": "300x250",
                            "content_type": "HTML/JS",
                            "impress": 100,
                            "click": 2,
                            "campaign_mu": 10,
                        }
                    ],
                },
                cache_path,
                start_day="2026-05-01",
                end_day="2026-05-31",
            )

            raw_text = cache_path.read_text(encoding="utf-8")
            payload = load_raw_rows_cache(cache_path)

        self.assertNotIn("secret-token", raw_text)
        self.assertNotIn("private@example.com", raw_text)
        self.assertEqual(payload["recordsTotal"], 1)
        self.assertEqual(payload["jobIds"], ["job-1"])
        self.assertEqual(payload["rows"][0]["impress"], 100)

    def test_resolve_raw_rows_bundle_reuses_existing_cache_without_fetch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cache_path = Path(tmp_dir) / "raw.json"
            write_raw_rows_cache(
                {"records_total": 1, "rows": [{"data_time": "2026-05-01", "impress": 100}]},
                cache_path,
                start_day="2026-05-01",
                end_day="2026-05-31",
            )

            def fetch_bundle() -> dict:
                raise AssertionError("fetch should not run when cache exists")

            bundle, resolved_path, source = resolve_raw_rows_bundle(
                start_day="2026-05-01",
                end_day="2026-05-31",
                raw_cache_json=str(cache_path),
                fetch_bundle=fetch_bundle,
            )

        self.assertEqual(source, "cache")
        self.assertEqual(resolved_path, cache_path)
        self.assertEqual(bundle["rows"][0]["impress"], 100)

    def test_resolve_raw_rows_bundle_refreshes_api_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cache_path = Path(tmp_dir) / "raw.json"
            write_raw_rows_cache(
                {"records_total": 1, "rows": [{"data_time": "2026-05-01", "impress": 100}]},
                cache_path,
                start_day="2026-05-01",
                end_day="2026-05-31",
            )

            bundle, resolved_path, source = resolve_raw_rows_bundle(
                start_day="2026-05-01",
                end_day="2026-05-31",
                raw_cache_json=str(cache_path),
                refresh_api=True,
                fetch_bundle=lambda: {"records_total": 1, "rows": [{"data_time": "2026-05-01", "impress": 200}]},
            )
            cached = load_raw_rows_cache(cache_path)

        self.assertEqual(source, "api")
        self.assertEqual(resolved_path, cache_path)
        self.assertEqual(bundle["rows"][0]["impress"], 200)
        self.assertEqual(cached["rows"][0]["impress"], 200)


if __name__ == "__main__":
    unittest.main()
