from __future__ import annotations

import unittest

from domain.ad_performance import aggregate_display_format_rows, apply_history_metadata
from domain.dsp_performance_cache import load_raw_rows_cache, write_raw_rows_cache


class DisplayFormatPerformanceDataTests(unittest.TestCase):
    def test_aggregate_display_rows_keeps_format_size_metrics_separate(self) -> None:
        payload = aggregate_display_format_rows(
            [
                {
                    "data_time": "2026-05-01",
                    "creative_id": "(1)image",
                    "size_id": "970x250",
                    "content_type": "圖像",
                    "impress": 1000,
                    "click": 10,
                    "campaign_mu": 50,
                },
                {
                    "data_time": "2026-05-01",
                    "creative_id": "(2)text-image",
                    "size_id": "970x250",
                    "content_type": "圖文",
                    "impress": 3000,
                    "click": 30,
                    "campaign_mu": 90,
                },
                {
                    "data_time": "2026-05-01",
                    "creative_id": "(3)live",
                    "size_id": "970x250",
                    "content_type": "直撥廣告",
                    "impress": 5000,
                    "click": 25,
                    "campaign_mu": 100,
                },
                {
                    "data_time": "2026-05-01",
                    "creative_id": "(4)zip",
                    "size_id": "970x250",
                    "content_type": "ZIP",
                    "impress": 500,
                    "click": 5,
                    "campaign_mu": 10,
                },
                {
                    "data_time": "2026-05-01",
                    "creative_id": "(5)unsupported",
                    "size_id": "970x250",
                    "content_type": "HTML/JS",
                    "impress": 9999,
                    "click": 99,
                    "campaign_mu": 999,
                },
            ],
            start_day="2026-05-01",
            end_day="2026-05-31",
        )

        by_key = {(item["adFormat"], item["material"]): item for item in payload["items"]}
        self.assertEqual(by_key[("圖像廣告", "970x250")]["impressions"], 1000)
        self.assertEqual(by_key[("圖文廣告", "970x250")]["impressions"], 3500)
        self.assertEqual(by_key[("直播廣告", "970x250")]["impressions"], 5000)
        self.assertNotIn(("HTML/JS", "970x250"), by_key)
        self.assertEqual(payload["contentTypeCounts"]["ZIP"], 1)

    def test_history_metadata_keeps_latest_month_as_display_period(self) -> None:
        payload = aggregate_display_format_rows(
            [
                {"data_time": "2026-04-01", "creative_id": "a", "size_id": "300x250", "content_type": "圖像", "impress": 100, "click": 1, "campaign_mu": 10},
                {"data_time": "2026-06-01", "creative_id": "b", "size_id": "300x250", "content_type": "圖像", "impress": 200, "click": 2, "campaign_mu": 20},
            ],
            start_day="2026-04-01",
            end_day="2026-06-30",
        )
        apply_history_metadata(payload, history_start_day="2026-04-01", history_end_day="2026-06-30")

        self.assertEqual(payload["startDay"], "2026-06-01")
        self.assertEqual(payload["endDay"], "2026-06-30")
        self.assertEqual(payload["historyStartDay"], "2026-04-01")
        self.assertEqual(payload["historyEndDay"], "2026-06-30")
        self.assertEqual(payload["months"], ["2026-04", "2026-06"])

    def test_display_rows_can_rebuild_from_raw_cache(self) -> None:
        with self.subTest("raw cache round trip"):
            import tempfile
            from pathlib import Path

            with tempfile.TemporaryDirectory() as tmp_dir:
                cache_path = Path(tmp_dir) / "raw.json"
                write_raw_rows_cache(
                    {
                        "records_total": 1,
                        "rows": [
                            {
                                "data_time": "2026-05-01",
                                "creative_id": "(1)image",
                                "size_id": "300x250",
                                "content_type": "圖像",
                                "impress": 123,
                                "click": 3,
                                "campaign_mu": 12,
                            }
                        ],
                    },
                    cache_path,
                    start_day="2026-05-01",
                    end_day="2026-05-31",
                )
                cached = load_raw_rows_cache(cache_path)

        payload = aggregate_display_format_rows(cached["rows"], start_day="2026-05-01", end_day="2026-05-31")
        self.assertEqual(payload["items"][0]["adFormat"], "圖像廣告")
        self.assertEqual(payload["items"][0]["impressions"], 123)


if __name__ == "__main__":
    unittest.main()
