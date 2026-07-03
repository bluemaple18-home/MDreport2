from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.build_monthly_performance_data import build_monthly_performance_payload


class MonthlyPerformanceDataTests(unittest.TestCase):
    def test_build_monthly_performance_payload_rolls_latest_three_months(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            standalone = root / "standalone-data.js"
            standalone.write_text(
                "window.MULTIFORCE_STANDALONE_DATA = "
                + json.dumps({"catalog": [{"nid": 7, "title": "內文全屏", "sizeIds": [36]}]}, ensure_ascii=False)
                + ";\n",
                encoding="utf-8",
            )
            db = root / "monthly_report.sqlite"
            conn = sqlite3.connect(db)
            try:
                conn.executescript(
                    """
                    CREATE TABLE monthly_report_runs (
                      id INTEGER PRIMARY KEY,
                      report_kind TEXT,
                      run_id TEXT,
                      end_day TEXT
                    );
                    CREATE TABLE monthly_report_rows (
                      source TEXT,
                      month TEXT,
                      creative_size_id TEXT,
                      site_name TEXT,
                      media_quality TEXT,
                      impress REAL,
                      click REAL,
                      advertiser_mu REAL,
                      impress_excluding_padding REAL
                    );
                    """
                )
                conn.execute(
                    "INSERT INTO monthly_report_runs(report_kind, run_id, end_day) VALUES (?, ?, ?)",
                    ("ssp_regular_monthly_zone_campaign_size", "run-june", "2026-06-30"),
                )
                conn.executemany(
                    """
                    INSERT INTO monthly_report_rows(
                      source, month, creative_size_id, site_name, media_quality, impress, click, advertiser_mu, impress_excluding_padding
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("ssp3_api", "2026-04", "內文全屏 (36)", "Plurk_PC", "知名媒體", 1000, 10, 50, 900),
                        ("ssp3_api", "2026-05", "內文全屏 (36)", "Plurk_PC", "知名媒體", 2000, 20, 100, 1800),
                        ("ssp3_api", "2026-06", "內文全屏 (36)", "Plurk_PC", "知名媒體", 3000, 30, 150, 2700),
                        ("ssp3_api", "2026-06", "內文全屏 (36)", "一般網站", "一般媒體", 100, 1, 10, 90),
                        ("ssp3_api:pb0_request", "2026-06", "", "", "", 9999, 0, 0, 0),
                    ],
                )
                conn.commit()
            finally:
                conn.close()

            payload = build_monthly_performance_payload(
                monthly_db=db,
                standalone_js=standalone,
                history_start_day="2026-04-01",
                history_end_day="2026-06-30",
            )

        self.assertEqual(payload["startDay"], "2026-06-01")
        self.assertEqual(payload["endDay"], "2026-06-30")
        self.assertEqual(payload["historyStartDay"], "2026-04-01")
        self.assertEqual(payload["historyEndDay"], "2026-06-30")
        self.assertEqual(payload["months"], ["2026-04", "2026-05", "2026-06"])
        self.assertEqual(payload["runId"], "run-june")
        item = payload["byNid"]["7"]
        self.assertEqual(item["month"], "2026-06")
        self.assertEqual(item["impressions"], 2790)
        self.assertEqual(item["famousSites"], ["Plurk_PC"])
        self.assertEqual([row["month"] for row in item["monthlyHistory"]], ["2026-04", "2026-05", "2026-06"])


if __name__ == "__main__":
    unittest.main()
