from __future__ import annotations

import unittest

from scripts.build_html_js_performance_data import aggregate_html_js_rows


class HtmlJsPerformanceDataTests(unittest.TestCase):
    def test_aggregate_html_js_rows_builds_standard_performance_metrics(self) -> None:
        payload = aggregate_html_js_rows(
            [
                {
                    "data_time": "2026-05-10",
                    "distributor_id": "營銷事業處",
                    "campaign_id": "(1)圖像 A",
                    "creative_id": "(100)圖像 A",
                    "size_id": "970x250",
                    "content_type": "HTML/JS",
                    "impress": 1000,
                    "click": 25,
                    "campaign_mu": 50,
                    "distributor_mu": 40,
                    "advertiser_mu": 30,
                },
                {
                    "data_time": "2026-05-11",
                    "distributor_id": "營銷事業處",
                    "campaign_id": "(2)momo直播 B",
                    "creative_id": "(101)直播 B",
                    "size_id": "970x250",
                    "content_type": "HTML/JS",
                    "impress": 3000,
                    "click": 75,
                    "campaign_mu": 150,
                    "distributor_mu": 120,
                    "advertiser_mu": 90,
                },
                {
                    "data_time": "2026-05-11",
                    "distributor_id": "營銷事業處",
                    "campaign_id": "(3)C",
                    "creative_id": "(102)C",
                    "size_id": "970x90",
                    "content_type": "HTML/JS",
                    "impress": 999,
                    "click": 9,
                    "campaign_mu": 99,
                },
                {
                    "data_time": "2026-05-11",
                    "distributor_id": "營銷事業處",
                    "campaign_id": "(4)D",
                    "creative_id": "(103)D",
                    "size_id": "970x250",
                    "content_type": "GIF",
                    "impress": 999,
                    "click": 9,
                    "campaign_mu": 99,
                },
            ],
            start_day="2026-05-01",
            end_day="2026-05-31",
        )

        self.assertEqual(payload["source"], "dsp_api_raw")
        self.assertEqual(len(payload["items"]), 2)
        by_display_format = {item["displayFormat"]: item for item in payload["items"]}
        image_item = by_display_format["圖像廣告"]
        live_item = by_display_format["直播廣告"]
        self.assertEqual(image_item["month"], "2026-05")
        self.assertEqual(image_item["adFormat"], "一般廣告")
        self.assertEqual(image_item["material"], "970x250")
        self.assertEqual(image_item["rows"], 1)
        self.assertEqual(image_item["impressions"], 1000)
        self.assertEqual(image_item["clicks"], 25)
        self.assertEqual(image_item["dspAmount"], 50)
        self.assertEqual(image_item["ctr"], 2.5)
        self.assertEqual(image_item["cpm"], 50)
        self.assertEqual(image_item["cpc"], 2)
        self.assertEqual(live_item["impressions"], 3000)
        self.assertEqual(live_item["clicks"], 75)

    def test_html_js_display_size_can_split_image_and_live_totals(self) -> None:
        payload = aggregate_html_js_rows(
            [
                {
                    "data_time": "2026-05-01",
                    "campaign_id": "(1)momo 圖像",
                    "creative_id": "(100)圖像 300x250",
                    "size_id": "300x250",
                    "content_type": "HTML/JS",
                    "impress": 3926623,
                    "click": 10528,
                    "campaign_mu": 71535.83,
                },
                {
                    "data_time": "2026-05-01",
                    "campaign_id": "(2)momo 直播",
                    "creative_id": "(101)直播 300x250",
                    "size_id": "300x250",
                    "content_type": "HTML/JS",
                    "impress": 1396041,
                    "click": 2264,
                    "campaign_mu": 11997.32,
                },
            ],
            start_day="2026-05-01",
            end_day="2026-05-31",
        )

        by_display_format = {item["displayFormat"]: item for item in payload["items"]}
        self.assertEqual(by_display_format["圖像廣告"]["impressions"], 3926623)
        self.assertEqual(by_display_format["直播廣告"]["impressions"], 1396041)
        self.assertEqual(sum(item["impressions"] for item in payload["items"]), 5322664)

    def test_html_js_live_split_uses_live_text_not_momo_brand(self) -> None:
        payload = aggregate_html_js_rows(
            [
                {
                    "data_time": "2026-05-01",
                    "campaign_id": "(1)momo 一般檔",
                    "creative_id": "(100)300x250",
                    "size_id": "300x250",
                    "content_type": "HTML/JS",
                    "impress": 100,
                    "click": 1,
                    "campaign_mu": 10,
                },
                {
                    "data_time": "2026-05-01",
                    "campaign_id": "(2)momo直播 檔期",
                    "creative_id": "(101)300x250",
                    "size_id": "300x250",
                    "content_type": "HTML/JS",
                    "impress": 200,
                    "click": 2,
                    "campaign_mu": 20,
                },
            ],
            start_day="2026-05-01",
            end_day="2026-05-31",
        )

        by_display_format = {item["displayFormat"]: item for item in payload["items"]}
        self.assertEqual(by_display_format["圖像廣告"]["impressions"], 100)
        self.assertEqual(by_display_format["直播廣告"]["impressions"], 200)


if __name__ == "__main__":
    unittest.main()
