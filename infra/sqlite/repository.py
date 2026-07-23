from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from domain.contracts import FieldContract
from infra.sqlite.ssp_media_demand import (
    build_ssp_media_demand_view,
    normalize_ssp_media_slot,
    resolve_default_ssp_media_slots,
)


@dataclass(frozen=True)
class TraceMeta:
    source_db_hash: str
    canonical_token: str
    template_version: str
    rule_version: str
    artifact_checksum: str
    template_id: str
    mapping_version: str
    rule_hash: str


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _coerce_int(value: object) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _coerce_float(value: object) -> float:
    try:
        return float(value or 0.0)
    except Exception:
        return 0.0


def _text(value: object) -> str:
    return str(value or "")


SSP_RAW_COLUMNS = [
    "source",
    "ts",
    "date",
    "hour",
    "placement_id",
    "placement_name",
    "request",
    "impression",
    "clicks",
    "revenue",
    "dsp_amount",
    "order_id",
    "order_name",
    "supplier_id",
    "supplier_name",
    "site_id",
    "site_name",
    "media_quality",
]

SSP_RAW_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ssp_raw (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  row_order INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT '',
  ts TEXT NOT NULL DEFAULT '',
  date TEXT NOT NULL DEFAULT '',
  hour INTEGER NOT NULL DEFAULT 0,
  placement_id INTEGER NOT NULL DEFAULT 0,
  placement_name TEXT NOT NULL DEFAULT '',
  request REAL NOT NULL DEFAULT 0.0,
  impression REAL NOT NULL DEFAULT 0.0,
  clicks REAL NOT NULL DEFAULT 0.0,
  revenue REAL NOT NULL DEFAULT 0.0,
  dsp_amount REAL NOT NULL DEFAULT 0.0,
  order_id TEXT NOT NULL DEFAULT '',
  order_name TEXT NOT NULL DEFAULT '',
  supplier_id INTEGER NOT NULL DEFAULT 0,
  supplier_name TEXT NOT NULL DEFAULT '',
  site_id INTEGER NOT NULL DEFAULT 0,
  site_name TEXT NOT NULL DEFAULT '',
  media_quality TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ssp_raw_row ON ssp_raw(row_order);
CREATE INDEX IF NOT EXISTS idx_ssp_raw_date ON ssp_raw(date);
CREATE INDEX IF NOT EXISTS idx_ssp_raw_placement_date ON ssp_raw(placement_id, date);
CREATE INDEX IF NOT EXISTS idx_ssp_raw_source_placement_date ON ssp_raw(source, placement_id, date);
"""

SSP_MEDIA_SLOT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ssp_media_slots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  runtime_env TEXT NOT NULL DEFAULT 'prod',
  category TEXT NOT NULL DEFAULT '',
  slot_order INTEGER NOT NULL DEFAULT 0,
  placement_id TEXT NOT NULL DEFAULT '',
  placement_name TEXT NOT NULL DEFAULT '',
  media_quality TEXT NOT NULL DEFAULT '',
  need_call INTEGER NOT NULL DEFAULT 0,
  target_fr TEXT NOT NULL DEFAULT '',
  remark TEXT NOT NULL DEFAULT '',
  media_target REAL NOT NULL DEFAULT 0.0,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ssp_media_slots_env_category
ON ssp_media_slots(runtime_env, category, slot_order);
"""

DSP_ORDER_ATTRIBUTION_REASON_CODES = {
    "distributor_misclassified",
    "should_be_excluded",
    "should_not_be_excluded",
    "other",
    "restore",
}

SSP_AD_GROUP_MONITOR_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ssp_ad_group_report_runs (
  run_id TEXT PRIMARY KEY,
  zone_group_id INTEGER NOT NULL DEFAULT 0,
  start_day TEXT NOT NULL DEFAULT '',
  end_day TEXT NOT NULL DEFAULT '',
  report_id INTEGER NOT NULL DEFAULT 0,
  records_total INTEGER NOT NULL DEFAULT 0,
  row_count INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT '',
  request_payload_json TEXT NOT NULL DEFAULT '{}',
  response_payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ssp_ad_group_report_runs_group_range
ON ssp_ad_group_report_runs(zone_group_id, start_day, end_day);

CREATE TABLE IF NOT EXISTS ssp_ad_group_daily_metrics (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  zone_group_id INTEGER NOT NULL DEFAULT 0,
  zone_group_name TEXT NOT NULL DEFAULT '',
  ad_format TEXT NOT NULL DEFAULT '',
  price_tier TEXT NOT NULL DEFAULT '',
  date TEXT NOT NULL DEFAULT '',
  zone_id INTEGER NOT NULL DEFAULT 0,
  zone_name TEXT NOT NULL DEFAULT '',
  request REAL NOT NULL DEFAULT 0.0,
  impress REAL NOT NULL DEFAULT 0.0,
  active_view REAL NOT NULL DEFAULT 0.0,
  active_view_rate REAL NOT NULL DEFAULT 0.0,
  click REAL NOT NULL DEFAULT 0.0,
  ctr REAL NOT NULL DEFAULT 0.0,
  ecpm REAL NOT NULL DEFAULT 0.0,
  ecpc REAL NOT NULL DEFAULT 0.0,
  invalid_impress REAL NOT NULL DEFAULT 0.0,
  invalid_click REAL NOT NULL DEFAULT 0.0,
  profit REAL NOT NULL DEFAULT 0.0,
  site_mu REAL NOT NULL DEFAULT 0.0,
  advertiser_mu REAL NOT NULL DEFAULT 0.0,
  dsp_ecpm REAL NOT NULL DEFAULT 0.0,
  dsp_ecpc REAL NOT NULL DEFAULT 0.0,
  updated_at TEXT NOT NULL DEFAULT '',
  UNIQUE(zone_group_id, date, zone_id)
);
CREATE INDEX IF NOT EXISTS idx_ssp_ad_group_metrics_group_date
ON ssp_ad_group_daily_metrics(zone_group_id, date);
CREATE INDEX IF NOT EXISTS idx_ssp_ad_group_metrics_format_tier
ON ssp_ad_group_daily_metrics(ad_format, price_tier, date);
"""

SSP_AD_GROUP_METRIC_COLUMNS = [
    "source",
    "zone_group_id",
    "zone_group_name",
    "ad_format",
    "price_tier",
    "date",
    "zone_id",
    "zone_name",
    "request",
    "impress",
    "active_view",
    "active_view_rate",
    "click",
    "ctr",
    "ecpm",
    "ecpc",
    "invalid_impress",
    "invalid_click",
    "profit",
    "site_mu",
    "advertiser_mu",
    "dsp_ecpm",
    "dsp_ecpc",
]

SSP_PERFORMANCE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ssp_performance_facts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dataset TEXT NOT NULL DEFAULT '',
  time_grain TEXT NOT NULL DEFAULT '',
  padding_scope TEXT NOT NULL DEFAULT '',
  pb INTEGER NOT NULL DEFAULT 0,
  run_id TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  ts TEXT NOT NULL DEFAULT '',
  date TEXT NOT NULL DEFAULT '',
  hour INTEGER NOT NULL DEFAULT 0,
  month TEXT NOT NULL DEFAULT '',
  supplier_id INTEGER NOT NULL DEFAULT 0,
  supplier_name TEXT NOT NULL DEFAULT '',
  site_id INTEGER NOT NULL DEFAULT 0,
  site_name TEXT NOT NULL DEFAULT '',
  media_quality TEXT NOT NULL DEFAULT '',
  placement_id INTEGER NOT NULL DEFAULT 0,
  placement_name TEXT NOT NULL DEFAULT '',
  zone_group_id INTEGER NOT NULL DEFAULT 0,
  zone_group_name TEXT NOT NULL DEFAULT '',
  ad_format TEXT NOT NULL DEFAULT '',
  price_tier TEXT NOT NULL DEFAULT '',
  campaign_id TEXT NOT NULL DEFAULT '',
  campaign_name TEXT NOT NULL DEFAULT '',
  creative_size_id TEXT NOT NULL DEFAULT '',
  request REAL NOT NULL DEFAULT 0.0,
  impression REAL NOT NULL DEFAULT 0.0,
  clicks REAL NOT NULL DEFAULT 0.0,
  revenue REAL NOT NULL DEFAULT 0.0,
  dsp_amount REAL NOT NULL DEFAULT 0.0,
  active_view REAL NOT NULL DEFAULT 0.0,
  active_view_rate REAL NOT NULL DEFAULT 0.0,
  ctr REAL NOT NULL DEFAULT 0.0,
  ecpm REAL NOT NULL DEFAULT 0.0,
  ecpc REAL NOT NULL DEFAULT 0.0,
  invalid_impress REAL NOT NULL DEFAULT 0.0,
  invalid_click REAL NOT NULL DEFAULT 0.0,
  profit REAL NOT NULL DEFAULT 0.0,
  site_mu REAL NOT NULL DEFAULT 0.0,
  advertiser_mu REAL NOT NULL DEFAULT 0.0,
  dsp_ecpm REAL NOT NULL DEFAULT 0.0,
  dsp_ecpc REAL NOT NULL DEFAULT 0.0,
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ssp_performance_dataset_scope_date
ON ssp_performance_facts(dataset, padding_scope, date);
CREATE INDEX IF NOT EXISTS idx_ssp_performance_zone_group_date
ON ssp_performance_facts(zone_group_id, date);
CREATE INDEX IF NOT EXISTS idx_ssp_performance_placement_date
ON ssp_performance_facts(placement_id, date);

CREATE TABLE IF NOT EXISTS ssp_zone_group_memberships (
  group_id INTEGER NOT NULL DEFAULT 0,
  group_name TEXT NOT NULL DEFAULT '',
  zone_id INTEGER NOT NULL DEFAULT 0,
  zone_name TEXT NOT NULL DEFAULT '',
  source_updated_at TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(group_id, zone_id)
);
CREATE INDEX IF NOT EXISTS idx_ssp_zone_group_memberships_zone
ON ssp_zone_group_memberships(zone_id);
"""

SSP_PERFORMANCE_COLUMNS = [
    "dataset",
    "time_grain",
    "padding_scope",
    "pb",
    "run_id",
    "source",
    "ts",
    "date",
    "hour",
    "month",
    "supplier_id",
    "supplier_name",
    "site_id",
    "site_name",
    "media_quality",
    "placement_id",
    "placement_name",
    "zone_group_id",
    "zone_group_name",
    "ad_format",
    "price_tier",
    "campaign_id",
    "campaign_name",
    "creative_size_id",
    "request",
    "impression",
    "clicks",
    "revenue",
    "dsp_amount",
    "active_view",
    "active_view_rate",
    "ctr",
    "ecpm",
    "ecpc",
    "invalid_impress",
    "invalid_click",
    "profit",
    "site_mu",
    "advertiser_mu",
    "dsp_ecpm",
    "dsp_ecpc",
]

MONTHLY_P4_TARGET_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_p4_targets (
  target_year INTEGER NOT NULL DEFAULT 2026,
  item_key TEXT NOT NULL DEFAULT '',
  month_index INTEGER NOT NULL DEFAULT 1,
  target_value REAL NOT NULL DEFAULT 0.0,
  label TEXT NOT NULL DEFAULT '',
  sort_order INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(target_year, item_key, month_index)
);
CREATE INDEX IF NOT EXISTS idx_monthly_p4_targets_year_item
ON monthly_p4_targets(target_year, item_key, sort_order);
"""

MONTHLY_P4_MANUAL_INPUT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_p4_manual_inputs (
  month TEXT NOT NULL DEFAULT '',
  input_key TEXT NOT NULL DEFAULT '',
  input_value REAL NOT NULL DEFAULT 0.0,
  note TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(month, input_key)
);
CREATE INDEX IF NOT EXISTS idx_monthly_p4_manual_inputs_month
ON monthly_p4_manual_inputs(month);
"""

MONTHLY_P4_CLOSED_METRIC_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_p4_closed_metrics (
  month TEXT NOT NULL DEFAULT '',
  metric_key TEXT NOT NULL DEFAULT '',
  metric_value REAL NOT NULL DEFAULT 0.0,
  source TEXT NOT NULL DEFAULT '',
  source_file TEXT NOT NULL DEFAULT '',
  source_cell TEXT NOT NULL DEFAULT '',
  source_payload_json TEXT NOT NULL DEFAULT '{}',
  closed_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(month, metric_key)
);
CREATE INDEX IF NOT EXISTS idx_monthly_p4_closed_metrics_month
ON monthly_p4_closed_metrics(month);
"""

MONTHLY_P4_TEST_INPUT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_p4_test_inputs (
  test_id TEXT NOT NULL DEFAULT 'default',
  month TEXT NOT NULL DEFAULT '',
  input_key TEXT NOT NULL DEFAULT '',
  input_value REAL NOT NULL DEFAULT 0.0,
  note TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(test_id, month, input_key)
);
CREATE INDEX IF NOT EXISTS idx_monthly_p4_test_inputs_case_month
ON monthly_p4_test_inputs(test_id, month);
"""

MONTHLY_P4_TEST_TEMPLATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_p4_test_templates (
  test_id TEXT NOT NULL DEFAULT 'default',
  template_kind TEXT NOT NULL DEFAULT '',
  original_filename TEXT NOT NULL DEFAULT '',
  stored_path TEXT NOT NULL DEFAULT '',
  file_size INTEGER NOT NULL DEFAULT 0,
  sheet_names_json TEXT NOT NULL DEFAULT '[]',
  snapshot_json TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(test_id, template_kind)
);
CREATE INDEX IF NOT EXISTS idx_monthly_p4_test_templates_case
ON monthly_p4_test_templates(test_id, template_kind);
"""

MONTHLY_DSP_ARCHIVE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_dsp_archives (
  month TEXT PRIMARY KEY,
  workflow TEXT NOT NULL DEFAULT 'dsp',
  marker TEXT NOT NULL DEFAULT '',
  source_row_count INTEGER NOT NULL DEFAULT 0,
  archive_row_count INTEGER NOT NULL DEFAULT 0,
  source_total REAL NOT NULL DEFAULT 0.0,
  archive_total REAL NOT NULL DEFAULT 0.0,
  status TEXT NOT NULL DEFAULT '',
  detail_json TEXT NOT NULL DEFAULT '',
  archived_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_monthly_dsp_archives_workflow
ON monthly_dsp_archives(workflow, month);
"""

MONTHLY_REPORT_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS monthly_report_runs (
  run_id TEXT PRIMARY KEY,
  source TEXT NOT NULL DEFAULT '',
  report_kind TEXT NOT NULL DEFAULT '',
  start_day TEXT NOT NULL DEFAULT '',
  end_day TEXT NOT NULL DEFAULT '',
  report_id INTEGER NOT NULL DEFAULT 0,
  records_total INTEGER NOT NULL DEFAULT 0,
  row_count INTEGER NOT NULL DEFAULT 0,
  pb INTEGER NOT NULL DEFAULT 1,
  request_payload_json TEXT NOT NULL DEFAULT '{}',
  response_payload_json TEXT NOT NULL DEFAULT '{}',
  sum_row_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_monthly_report_runs_kind_range
ON monthly_report_runs(report_kind, start_day, end_day);

CREATE TABLE IF NOT EXISTS monthly_report_rows (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  month TEXT NOT NULL DEFAULT '',
  data_time TEXT NOT NULL DEFAULT '',
  site_id INTEGER NOT NULL DEFAULT 0,
  site_name TEXT NOT NULL DEFAULT '',
  zone_id INTEGER NOT NULL DEFAULT 0,
  zone_name TEXT NOT NULL DEFAULT '',
  campaign_id TEXT NOT NULL DEFAULT '',
  campaign_name TEXT NOT NULL DEFAULT '',
  creative_size_id TEXT NOT NULL DEFAULT '',
  media_quality TEXT NOT NULL DEFAULT '',
  ad_format TEXT NOT NULL DEFAULT '',
  ad_format_rule TEXT NOT NULL DEFAULT '',
  request REAL NOT NULL DEFAULT 0.0,
  request_including_padding REAL NOT NULL DEFAULT 0.0,
  request_excluding_padding REAL NOT NULL DEFAULT 0.0,
  impress REAL NOT NULL DEFAULT 0.0,
  active_view REAL NOT NULL DEFAULT 0.0,
  active_view_rate REAL NOT NULL DEFAULT 0.0,
  click REAL NOT NULL DEFAULT 0.0,
  ctr REAL NOT NULL DEFAULT 0.0,
  ecpm REAL NOT NULL DEFAULT 0.0,
  ecpc REAL NOT NULL DEFAULT 0.0,
  invalid_impress REAL NOT NULL DEFAULT 0.0,
  invalid_click REAL NOT NULL DEFAULT 0.0,
  profit REAL NOT NULL DEFAULT 0.0,
  site_mu REAL NOT NULL DEFAULT 0.0,
  advertiser_mu REAL NOT NULL DEFAULT 0.0,
  dsp_ecpm REAL NOT NULL DEFAULT 0.0,
  dsp_ecpc REAL NOT NULL DEFAULT 0.0,
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_monthly_report_rows_month
ON monthly_report_rows(month);
CREATE INDEX IF NOT EXISTS idx_monthly_report_rows_zone
ON monthly_report_rows(month, zone_id);

CREATE TABLE IF NOT EXISTS monthly_country_rows (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  month TEXT NOT NULL DEFAULT '',
  data_time TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '',
  country_scope TEXT NOT NULL DEFAULT 'total',
  zone_group_id INTEGER NOT NULL DEFAULT 0,
  request REAL NOT NULL DEFAULT 0.0,
  impress REAL NOT NULL DEFAULT 0.0,
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_monthly_country_rows_month_country
ON monthly_country_rows(month, country);

CREATE TABLE IF NOT EXISTS monthly_chart_snapshots (
  snapshot_id TEXT PRIMARY KEY,
  chart_key TEXT NOT NULL DEFAULT '',
  month TEXT NOT NULL DEFAULT '',
  start_day TEXT NOT NULL DEFAULT '',
  end_day TEXT NOT NULL DEFAULT '',
  source_run_id TEXT NOT NULL DEFAULT '',
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_monthly_chart_snapshots_key_month
ON monthly_chart_snapshots(chart_key, month, created_at);

CREATE TABLE IF NOT EXISTS monthly_zone_groups (
  group_id INTEGER NOT NULL DEFAULT 0,
  group_name TEXT NOT NULL DEFAULT '',
  zone_id INTEGER NOT NULL DEFAULT 0,
  zone_name TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(group_id, zone_id)
);
"""

MONTHLY_REPORT_ROW_COLUMNS = [
    "source",
    "month",
    "data_time",
    "site_id",
    "site_name",
    "zone_id",
    "zone_name",
    "campaign_id",
    "campaign_name",
    "creative_size_id",
    "media_quality",
    "ad_format",
    "ad_format_rule",
    "request",
    "request_including_padding",
    "request_excluding_padding",
    "impress",
    "impress_including_padding",
    "impress_excluding_padding",
    "active_view",
    "active_view_rate",
    "click",
    "ctr",
    "ecpm",
    "ecpc",
    "invalid_impress",
    "invalid_click",
    "profit",
    "site_mu",
    "advertiser_mu",
    "dsp_ecpm",
    "dsp_ecpc",
]

MONTHLY_P4_DEFAULT_TARGETS: list[dict[str, object]] = [
    {
        "item_key": "mf_marketing",
        "label": "內經銷商-營銷處",
        "sort_order": 10,
        "values": [7193000, 5273000, 4714000, 5012000, 5551000, 6115000, 7080000, 7030000, 7030000, 7055000, 7619000, 8584000],
    },
    {
        "item_key": "mf_strategy",
        "label": "內經銷商-策略部",
        "sort_order": 20,
        "values": [150000, 150000, 150000, 150000, 150000, 150000, 150000, 150000, 150000, 150000, 150000, 150000],
    },
    {
        "item_key": "external_total",
        "label": "外_經銷商(自操)",
        "sort_order": 30,
        "values": [1175000, 1175000, 1345000, 1350000, 1295000, 1455000, 1300000, 1355000, 1640000, 1285000, 1385000, 1445000],
    },
    {
        "item_key": "hb_revenue",
        "label": "串接收入 (HB)",
        "sort_order": 40,
        "values": [110000, 110000, 110000, 110000, 150000, 150000, 150000, 150000, 170000, 170000, 170000, 170000],
    },
    {
        "item_key": "external_beiliu_io",
        "label": "外部經銷商北流委刊IO",
        "sort_order": 50,
        "values": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    },
    {
        "item_key": "data_fee",
        "label": "數據費: 外經銷,自操額5%",
        "sort_order": 60,
        "values": [51250, 51250, 59750, 60000, 57250, 65250, 57500, 60250, 74000, 56750, 61250, 64250],
    },
    {
        "item_key": "remaining_traffic_revenue",
        "label": "剩餘流量變現(無成本)",
        "sort_order": 70,
        "values": [168000, 168000, 168000, 168000, 168000, 168000, 168000, 168000, 168000, 168000, 168000, 168000],
    },
]


class SQLiteRepository:
    def __init__(self, db_path: Path, *, project_root: Path | None = None, field_contract: FieldContract | None = None) -> None:
        self.db_path = db_path.resolve()
        if field_contract is None and project_root is None:
            raise ValueError("SQLiteRepository 需要明確 project_root 或 field_contract")
        self.project_root = project_root.resolve() if project_root is not None else None
        self.field_contract = field_contract or FieldContract.load(self.project_root / "contracts" / "fields_contract.json")
        self.canonical_columns = self.field_contract.field_names
        self.modify_allowed_columns = self.field_contract.manual_fields

    def connect(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise FileNotFoundError(f"DB 不存在: {self.db_path}")
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    @property
    def monthly_report_db_path(self) -> Path:
        if self.project_root is not None:
            return (self.project_root / "data" / "monthly_report.sqlite").resolve()
        return (self.db_path.parent / "monthly_report.sqlite").resolve()

    def connect_monthly_report(self) -> sqlite3.Connection:
        db_path = self.monthly_report_db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=30.0)
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _hash_payload(self, payload: object) -> str:
        data = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(data.encode("utf-8")).hexdigest()

    def _read_canonical_snapshot(self, conn: sqlite3.Connection, workflow: str) -> list[dict]:
        cur = conn.execute(
            "SELECT row_order, " + ", ".join(self.canonical_columns) + ", updated_at FROM canonical_raw WHERE workflow = ? ORDER BY row_order ASC",
            (workflow,),
        )
        rows: list[dict] = []
        for raw in cur.fetchall():
            row: dict[str, object] = {
                "row_order": int(raw[0]),
            }
            for idx, col in enumerate(self.canonical_columns, start=1):
                row[col] = raw[idx]
            row["updated_at"] = raw[len(self.canonical_columns) + 1]
            rows.append(row)
        return rows

    def _read_workflow_snapshot(self, conn: sqlite3.Connection, workflow: str) -> list[dict]:
        if workflow == "ssp":
            return self.read_ssp_raw_rows_in_tx(conn)
        rows = self._read_canonical_snapshot(conn, workflow)
        if workflow == "dsp":
            return self._apply_dsp_order_attributions_in_tx(conn, rows)
        return rows

    def workflow_columns(self, workflow: str) -> list[str]:
        if workflow == "ssp":
            return list(SSP_RAW_COLUMNS)
        return list(self.canonical_columns)

    def canonical_token(self, conn: sqlite3.Connection, workflow: str) -> str:
        if workflow == "ssp":
            self._ensure_ssp_raw_table(conn)
            row = conn.execute(
                """
                SELECT
                  COUNT(1),
                  MIN(date),
                  MAX(date),
                  MAX(updated_at),
                  COALESCE(SUM(request), 0.0),
                  COALESCE(SUM(impression), 0.0),
                  COALESCE(SUM(clicks), 0.0),
                  COALESCE(SUM(revenue), 0.0),
                  COALESCE(SUM(dsp_amount), 0.0)
                FROM ssp_raw
                """
            ).fetchone()
            return self._hash_payload({"workflow": workflow, "summary": list(row or [])})
        rows = self._read_workflow_snapshot(conn, workflow)
        return self._hash_payload(rows)

    def _ensure_tables(self, conn: sqlite3.Connection) -> None:
        exists = conn.execute(
            "SELECT COUNT(1) FROM sqlite_master WHERE type='table' AND name='canonical_raw'"
        ).fetchone()
        if not exists or int(exists[0] or 0) <= 0:
            raise RuntimeError("缺少 canonical_raw，請先執行 bootstrap init")

    def _ensure_ssp_raw_table(self, conn: sqlite3.Connection) -> None:
        conn.executescript(SSP_RAW_TABLE_SQL)
        existing_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(ssp_raw)").fetchall()
            if row
        }
        required_columns = {
            "media_quality": "TEXT NOT NULL DEFAULT ''",
        }
        for column_name, column_sql in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE ssp_raw ADD COLUMN {column_name} {column_sql}")

    def _ensure_dsp_order_attribution_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS dsp_order_attribution_history (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              batch_id TEXT NOT NULL DEFAULT '',
              workflow TEXT NOT NULL DEFAULT 'dsp',
              order_id TEXT NOT NULL DEFAULT '',
              target_type TEXT NOT NULL DEFAULT 'distributor',
              target_distributor TEXT NOT NULL DEFAULT '',
              reason_code TEXT NOT NULL DEFAULT '',
              reason_text TEXT NOT NULL DEFAULT '',
              actor_email TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_dsp_order_attribution_latest
            ON dsp_order_attribution_history(workflow, order_id, id DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_dsp_order_attribution_batch
            ON dsp_order_attribution_history(batch_id, id)
            """
        )

    def _latest_dsp_order_attributions_in_tx(self, conn: sqlite3.Connection) -> dict[str, dict[str, object]]:
        self._ensure_dsp_order_attribution_table(conn)
        rows = conn.execute(
            """
            SELECT h.id, h.batch_id, h.order_id, h.target_type, h.target_distributor,
                   h.reason_code, h.reason_text, h.actor_email, h.created_at
            FROM dsp_order_attribution_history h
            JOIN (
              SELECT order_id, MAX(id) AS latest_id
              FROM dsp_order_attribution_history
              WHERE workflow = 'dsp'
              GROUP BY order_id
            ) latest ON latest.latest_id = h.id
            ORDER BY h.id ASC
            """
        ).fetchall()
        return {
            str(row[2] or ""): {
                "id": int(row[0] or 0),
                "batch_id": str(row[1] or ""),
                "order_id": str(row[2] or ""),
                "target_type": str(row[3] or ""),
                "target_distributor": str(row[4] or ""),
                "reason_code": str(row[5] or ""),
                "reason_text": str(row[6] or ""),
                "actor_email": str(row[7] or ""),
                "created_at": str(row[8] or ""),
            }
            for row in rows
            if str(row[2] or "")
        }

    def _apply_dsp_order_attributions_in_tx(
        self,
        conn: sqlite3.Connection,
        rows: list[dict],
    ) -> list[dict]:
        latest = self._latest_dsp_order_attributions_in_tx(conn)
        distributor_profiles: dict[str, dict[str, str]] = {}
        for source_row in rows:
            distributor = str(source_row.get("最終經銷商") or source_row.get("經銷商") or "").strip()
            if not distributor or distributor in distributor_profiles:
                continue
            distributor_profiles[distributor] = {
                field: str(source_row.get(field) or "")
                for field in ("規則命中_經銷商", "分類層級B", "分類層級C", "分類層級D")
            }
        resolved_rows: list[dict] = []
        for source_row in rows:
            row = dict(source_row)
            system_distributor = str(row.get("最終經銷商") or row.get("經銷商") or "").strip()
            row["系統最終經銷商"] = system_distributor
            row["人工歸屬修正"] = False
            row["歸屬狀態"] = "system"
            row["歸屬修正批次"] = ""
            event = latest.get(str(row.get("訂單") or "").strip())
            if not event or event["target_type"] == "system":
                resolved_rows.append(row)
                continue
            target_type = str(event["target_type"] or "")
            row["人工歸屬修正"] = True
            row["歸屬狀態"] = target_type
            row["歸屬修正批次"] = str(event["batch_id"] or "")
            row["最終來源_經銷商"] = "manual_order_attribution"
            if target_type == "excluded":
                row["最終經銷商"] = "排除區"
                row["分類層級B"] = ""
                row["分類層級C"] = ""
                row["分類層級D"] = ""
                resolved_rows.append(row)
                continue
            target_distributor = str(event["target_distributor"] or "").strip()
            row["最終經銷商"] = target_distributor
            profile = distributor_profiles.get(target_distributor, {})
            for field in ("規則命中_經銷商", "分類層級B", "分類層級C", "分類層級D"):
                row[field] = profile.get(field, "")
            row["最終來源_經銷商"] = "manual_order_attribution"
            resolved_rows.append(row)
        return resolved_rows

    def append_dsp_order_attribution_batch_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        changes: list[dict],
        reason_code: str,
        reason_text: str,
        actor_email: str,
    ) -> dict[str, object]:
        self._ensure_tables(conn)
        self._ensure_dsp_order_attribution_table(conn)
        validated = self.validate_dsp_order_attribution_changes_in_tx(
            conn,
            changes=changes,
            reason_code=reason_code,
            reason_text=reason_text,
            actor_email=actor_email,
        )
        normalized_changes = list(validated["changes"])
        normalized_reason = str(validated["reason_code"])
        normalized_reason_text = str(validated["reason_text"])
        normalized_actor = str(validated["actor_email"])

        batch_id = f"dsp-attribution-{uuid.uuid4().hex}"
        now = _now()
        for change in normalized_changes:
            conn.execute(
                """
                INSERT INTO dsp_order_attribution_history(
                  batch_id, workflow, order_id, target_type, target_distributor,
                  reason_code, reason_text, actor_email, created_at
                ) VALUES (?, 'dsp', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    change["order_id"],
                    change["target_type"],
                    change["target_distributor"],
                    normalized_reason,
                    normalized_reason_text,
                    normalized_actor,
                    now,
                ),
            )
        return {"batch_id": batch_id, "changed_count": len(normalized_changes)}

    def validate_dsp_order_attribution_changes_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        changes: list[dict],
        reason_code: str,
        reason_text: str,
        actor_email: str,
    ) -> dict[str, object]:
        self._ensure_tables(conn)
        normalized_reason = str(reason_code or "").strip()
        normalized_reason_text = str(reason_text or "").strip()
        normalized_actor = str(actor_email or "").strip()
        if normalized_reason not in DSP_ORDER_ATTRIBUTION_REASON_CODES:
            raise ValueError("不支援的訂單歸屬修正原因")
        if normalized_reason == "other" and not normalized_reason_text:
            raise ValueError("選擇其他原因時必須填寫其他原因說明")
        if not normalized_actor:
            raise ValueError("訂單歸屬修正缺少操作者 email")
        if not isinstance(changes, list) or not changes:
            raise ValueError("訂單歸屬修正至少需要一張訂單")

        raw_rows = self._read_canonical_snapshot(conn, "dsp")
        known_orders = {str(row.get("訂單") or "").strip() for row in raw_rows}
        known_distributors = {
            str(row.get("最終經銷商") or row.get("經銷商") or "").strip()
            for row in raw_rows
            if str(row.get("最終經銷商") or row.get("經銷商") or "").strip()
        }
        normalized_changes: list[dict[str, str]] = []
        seen_orders: set[str] = set()
        for change in changes:
            order_id = str(change.get("order_id") or "").strip()
            if not order_id or order_id not in known_orders:
                raise ValueError(f"找不到 DSP 訂單: {order_id or '(empty)'}")
            if order_id in seen_orders:
                raise ValueError(f"同一批次重複指定 DSP 訂單: {order_id}")
            seen_orders.add(order_id)
            target_type = str(change.get("target_type") or "distributor").strip()
            target_distributor = str(change.get("target_distributor") or "").strip()
            if target_type not in {"distributor", "excluded", "system"}:
                raise ValueError(f"不支援的訂單歸屬類型: {target_type}")
            if target_type == "distributor" and target_distributor not in known_distributors:
                raise ValueError(f"目標必須是既有經銷商: {target_distributor or '(empty)'}")
            if target_type != "distributor":
                target_distributor = ""
            normalized_changes.append(
                {
                    "order_id": order_id,
                    "target_type": target_type,
                    "target_distributor": target_distributor,
                }
            )
        return {
            "changes": normalized_changes,
            "reason_code": normalized_reason,
            "reason_text": normalized_reason_text,
            "actor_email": normalized_actor,
            "known_distributors": sorted(known_distributors),
        }

    def read_dsp_order_attribution_history_in_tx(
        self,
        conn: sqlite3.Connection,
        order_ids: list[str] | None = None,
    ) -> list[dict[str, object]]:
        self._ensure_dsp_order_attribution_table(conn)
        normalized_order_ids = [str(value or "").strip() for value in (order_ids or []) if str(value or "").strip()]
        params: list[object] = []
        where_sql = "WHERE workflow = 'dsp'"
        if normalized_order_ids:
            placeholders = ", ".join("?" for _ in normalized_order_ids)
            where_sql += f" AND order_id IN ({placeholders})"
            params.extend(normalized_order_ids)
        rows = conn.execute(
            f"""
            SELECT id, batch_id, order_id, target_type, target_distributor,
                   reason_code, reason_text, actor_email, created_at
            FROM dsp_order_attribution_history
            {where_sql}
            ORDER BY id DESC
            """,
            params,
        ).fetchall()
        return [
            {
                "id": int(row[0] or 0),
                "batch_id": str(row[1] or ""),
                "order_id": str(row[2] or ""),
                "target_type": str(row[3] or ""),
                "target_distributor": str(row[4] or ""),
                "reason_code": str(row[5] or ""),
                "reason_text": str(row[6] or ""),
                "actor_email": str(row[7] or ""),
                "created_at": str(row[8] or ""),
            }
            for row in rows
        ]

    def _ensure_ssp_media_slots_table(self, conn: sqlite3.Connection) -> None:
        conn.executescript(SSP_MEDIA_SLOT_TABLE_SQL)
        existing_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(ssp_media_slots)").fetchall()
            if row
        }
        required_columns = {
            "media_quality": "TEXT NOT NULL DEFAULT ''",
            "need_call": "INTEGER NOT NULL DEFAULT 0",
            "target_fr": "TEXT NOT NULL DEFAULT ''",
        }
        for column_name, column_sql in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE ssp_media_slots ADD COLUMN {column_name} {column_sql}")

    def _ensure_ssp_performance_tables(self, conn: sqlite3.Connection) -> None:
        conn.executescript(SSP_PERFORMANCE_TABLE_SQL)
        existing_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(ssp_performance_facts)").fetchall()
            if row
        }
        required_columns = {
            "media_quality": "TEXT NOT NULL DEFAULT ''",
        }
        for column_name, column_sql in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE ssp_performance_facts ADD COLUMN {column_name} {column_sql}")

    def _ensure_ssp_ad_group_monitor_tables(self, conn: sqlite3.Connection) -> None:
        conn.executescript(SSP_AD_GROUP_MONITOR_TABLE_SQL)
        existing_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(ssp_ad_group_daily_metrics)").fetchall()
            if row
        }
        required_columns = {
            "zone_group_name": "TEXT NOT NULL DEFAULT ''",
            "ad_format": "TEXT NOT NULL DEFAULT ''",
            "price_tier": "TEXT NOT NULL DEFAULT ''",
        }
        for column_name, column_sql in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE ssp_ad_group_daily_metrics ADD COLUMN {column_name} {column_sql}")

    def _insert_ssp_performance_fact(self, conn: sqlite3.Connection, row: dict[str, object], now: str) -> None:
        self._ensure_ssp_performance_tables(conn)
        values: list[object] = []
        for col in SSP_PERFORMANCE_COLUMNS:
            value = row.get(col, "")
            if col in {
                "pb",
                "hour",
                "supplier_id",
                "site_id",
                "placement_id",
                "zone_group_id",
            }:
                values.append(_coerce_int(value))
            elif col in {
                "request",
                "impression",
                "clicks",
                "revenue",
                "dsp_amount",
                "active_view",
                "active_view_rate",
                "ctr",
                "ecpm",
                "ecpc",
                "invalid_impress",
                "invalid_click",
                "profit",
                "site_mu",
                "advertiser_mu",
                "dsp_ecpm",
                "dsp_ecpc",
            }:
                values.append(_coerce_float(value))
            else:
                values.append(_text(value))
        columns_sql = ", ".join([*SSP_PERFORMANCE_COLUMNS, "updated_at"])
        placeholders = ", ".join("?" for _ in range(len(SSP_PERFORMANCE_COLUMNS) + 1))
        conn.execute(
            f"INSERT INTO ssp_performance_facts({columns_sql}) VALUES ({placeholders})",
            (*values, now),
        )

    def _save_ssp_raw_performance_facts(
        self,
        conn: sqlite3.Connection,
        rows: list[dict],
        now: str,
        *,
        padding_scope: str = "including_padding",
        pb: int = 0,
        replace_days: set[str] | None = None,
    ) -> None:
        self._ensure_ssp_performance_tables(conn)
        if replace_days:
            placeholders = ", ".join("?" for _ in replace_days)
            conn.execute(
                f"""
                DELETE FROM ssp_performance_facts
                WHERE dataset = ? AND padding_scope = ? AND date IN ({placeholders})
                """,
                ("placement_hourly", padding_scope, *sorted(replace_days)),
            )
        else:
            conn.execute(
                "DELETE FROM ssp_performance_facts WHERE dataset = ? AND padding_scope = ?",
                ("placement_hourly", padding_scope),
            )
        for row in rows:
            self._insert_ssp_performance_fact(
                conn,
                {
                    "dataset": "placement_hourly",
                    "time_grain": "hourly",
                    "padding_scope": padding_scope,
                    "pb": pb,
                    "source": row.get("source"),
                    "ts": row.get("ts"),
                    "date": row.get("date"),
                    "hour": row.get("hour"),
                    "placement_id": row.get("placement_id"),
                    "placement_name": row.get("placement_name"),
                    "supplier_id": row.get("supplier_id"),
                    "supplier_name": row.get("supplier_name"),
                    "site_id": row.get("site_id"),
                    "site_name": row.get("site_name"),
                    "media_quality": row.get("media_quality"),
                    "request": row.get("request"),
                    "impression": row.get("impression"),
                    "clicks": row.get("clicks"),
                    "revenue": row.get("revenue"),
                    "dsp_amount": row.get("dsp_amount"),
                    "profit": row.get("revenue"),
                    "advertiser_mu": row.get("dsp_amount"),
                },
                now,
            )

    def save_ssp_placement_performance_facts(
        self,
        conn: sqlite3.Connection,
        rows: list[dict],
        *,
        padding_scope: str,
        pb: int,
        replace_days: set[str],
    ) -> int:
        now = _now()
        self._save_ssp_raw_performance_facts(
            conn,
            rows,
            now,
            padding_scope=str(padding_scope or ""),
            pb=int(pb),
            replace_days=replace_days,
        )
        return len(rows)

    def _save_ssp_ad_group_performance_facts(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: str,
        zone_group_id: int,
        start_day: str,
        end_day: str,
        rows: list[dict],
        now: str,
    ) -> None:
        self._ensure_ssp_performance_tables(conn)
        conn.execute(
            """
            DELETE FROM ssp_performance_facts
            WHERE dataset = ? AND padding_scope = ? AND zone_group_id = ? AND date >= ? AND date <= ?
            """,
            ("ad_group_daily", "excluding_padding", int(zone_group_id), str(start_day), str(end_day)),
        )
        for row in rows:
            self._insert_ssp_performance_fact(
                conn,
                {
                    "dataset": "ad_group_daily",
                    "time_grain": "daily",
                    "padding_scope": "excluding_padding",
                    "pb": 1,
                    "run_id": row.get("run_id") or run_id,
                    "source": row.get("source"),
                    "date": row.get("date"),
                    "placement_id": row.get("zone_id"),
                    "placement_name": row.get("zone_name"),
                    "zone_group_id": row.get("zone_group_id") or zone_group_id,
                    "zone_group_name": row.get("zone_group_name"),
                    "ad_format": row.get("ad_format"),
                    "price_tier": row.get("price_tier"),
                    "request": row.get("request"),
                    "impression": row.get("impress"),
                    "clicks": row.get("click"),
                    "revenue": row.get("profit"),
                    "dsp_amount": row.get("advertiser_mu"),
                    "active_view": row.get("active_view"),
                    "active_view_rate": row.get("active_view_rate"),
                    "ctr": row.get("ctr"),
                    "ecpm": row.get("ecpm"),
                    "ecpc": row.get("ecpc"),
                    "invalid_impress": row.get("invalid_impress"),
                    "invalid_click": row.get("invalid_click"),
                    "profit": row.get("profit"),
                    "site_mu": row.get("site_mu"),
                    "advertiser_mu": row.get("advertiser_mu"),
                    "dsp_ecpm": row.get("dsp_ecpm"),
                    "dsp_ecpc": row.get("dsp_ecpc"),
                },
                now,
            )

    def _ensure_monthly_p4_tables(self, conn: sqlite3.Connection) -> None:
        conn.executescript(MONTHLY_P4_TARGET_TABLE_SQL)
        conn.executescript(MONTHLY_P4_MANUAL_INPUT_TABLE_SQL)
        conn.executescript(MONTHLY_P4_CLOSED_METRIC_TABLE_SQL)
        existing = conn.execute("SELECT COUNT(1) FROM monthly_p4_targets").fetchone()
        if existing and int(existing[0] or 0) > 0:
            return
        now = _now()
        for item in MONTHLY_P4_DEFAULT_TARGETS:
            values = list(item["values"])
            for idx, value in enumerate(values, start=1):
                conn.execute(
                    """
                    INSERT OR REPLACE INTO monthly_p4_targets(
                      target_year, item_key, month_index, target_value, label, sort_order, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        2026,
                        str(item["item_key"]),
                        idx,
                        float(value or 0.0),
                        str(item["label"]),
                        int(item["sort_order"]),
                        now,
                    ),
                )

    def _ensure_monthly_p4_test_tables(self, conn: sqlite3.Connection) -> None:
        conn.executescript(MONTHLY_P4_TEST_INPUT_TABLE_SQL)
        conn.executescript(MONTHLY_P4_TEST_TEMPLATE_TABLE_SQL)
        existing_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(monthly_p4_test_templates)").fetchall()
            if row
        }
        if "snapshot_json" not in existing_columns:
            conn.execute("ALTER TABLE monthly_p4_test_templates ADD COLUMN snapshot_json TEXT NOT NULL DEFAULT '{}'")

    def _ensure_monthly_dsp_archive_table(self, conn: sqlite3.Connection) -> None:
        conn.executescript(MONTHLY_DSP_ARCHIVE_TABLE_SQL)

    def _ensure_monthly_report_tables(self, conn: sqlite3.Connection) -> None:
        conn.executescript(MONTHLY_REPORT_TABLE_SQL)
        existing_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(monthly_report_rows)").fetchall()
            if row
        }
        required_columns = {
            "site_id": "INTEGER NOT NULL DEFAULT 0",
            "site_name": "TEXT NOT NULL DEFAULT ''",
            "media_quality": "TEXT NOT NULL DEFAULT ''",
            "ad_format": "TEXT NOT NULL DEFAULT ''",
            "ad_format_rule": "TEXT NOT NULL DEFAULT ''",
            "request_including_padding": "REAL NOT NULL DEFAULT 0.0",
            "request_excluding_padding": "REAL NOT NULL DEFAULT 0.0",
            "impress_including_padding": "REAL NOT NULL DEFAULT 0.0",
            "impress_excluding_padding": "REAL NOT NULL DEFAULT 0.0",
        }
        for column_name, column_sql in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE monthly_report_rows ADD COLUMN {column_name} {column_sql}")
        country_columns = {
            str(row[1] or "")
            for row in conn.execute("PRAGMA table_info(monthly_country_rows)").fetchall()
            if row
        }
        country_required_columns = {
            "country_scope": "TEXT NOT NULL DEFAULT 'total'",
            "zone_group_id": "INTEGER NOT NULL DEFAULT 0",
        }
        for column_name, column_sql in country_required_columns.items():
            if column_name not in country_columns:
                conn.execute(f"ALTER TABLE monthly_country_rows ADD COLUMN {column_name} {column_sql}")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_monthly_country_rows_month_scope
            ON monthly_country_rows(month, country_scope, zone_group_id)
            """
        )

    def save_canonical_rows(self, conn: sqlite3.Connection, workflow: str, rows: list[dict]) -> int:
        self._ensure_tables(conn)
        conn.execute("DELETE FROM canonical_raw WHERE workflow = ?", (workflow,))
        now = _now()
        for idx, row in enumerate(rows):
            values = [row.get(col, self.field_contract.by_name[col].default) for col in self.canonical_columns]
            normalized = []
            for i, v in enumerate(values):
                col = self.canonical_columns[i]
                spec = self.field_contract.by_name[col]
                if spec.field_type == "real":
                    try:
                        normalized.append(float(v))
                    except Exception:
                        normalized.append(float(spec.default or 0.0))
                else:
                    normalized.append(str(v or ""))
            insert_columns = ["workflow", "row_order", *self.canonical_columns, "updated_at"]
            placeholders = ", ".join("?" for _ in insert_columns)
            columns_sql = ", ".join(insert_columns)
            conn.execute(
                f"INSERT INTO canonical_raw({columns_sql}) VALUES ({placeholders})",
                (workflow, idx, *normalized, now),
            )
        return len(rows)

    def replace_canonical_rows(self, workflow: str, rows: list[dict]) -> int:
        with self.connect() as conn:
            changed = self.save_canonical_rows(conn, workflow, rows)
            conn.commit()
            return changed

    def _insert_ssp_raw_row(self, conn: sqlite3.Connection, *, row_order: int, row: dict, now: str) -> None:
        values = [row.get(col, "") for col in SSP_RAW_COLUMNS]
        normalized: list[object] = []
        for col, value in zip(SSP_RAW_COLUMNS, values):
            if col in {"hour", "placement_id", "supplier_id", "site_id"}:
                try:
                    normalized.append(int(value or 0))
                except Exception:
                    normalized.append(0)
            elif col in {"request", "impression", "clicks", "revenue", "dsp_amount"}:
                try:
                    normalized.append(float(value or 0.0))
                except Exception:
                    normalized.append(0.0)
            else:
                normalized.append(str(value or ""))
        columns_sql = ", ".join(["row_order", *SSP_RAW_COLUMNS, "updated_at"])
        placeholders = ", ".join("?" for _ in range(len(SSP_RAW_COLUMNS) + 2))
        conn.execute(
            f"INSERT INTO ssp_raw({columns_sql}) VALUES ({placeholders})",
            (row_order, *normalized, now),
        )

    def save_ssp_raw_rows(self, conn: sqlite3.Connection, rows: list[dict]) -> int:
        self._ensure_ssp_raw_table(conn)
        conn.execute("DELETE FROM ssp_raw")
        now = _now()
        for idx, row in enumerate(rows):
            self._insert_ssp_raw_row(conn, row_order=idx, row=row, now=now)
        self._save_ssp_raw_performance_facts(conn, rows, now)
        return len(rows)

    def replace_ssp_raw_rows_for_days_in_tx(
        self,
        conn: sqlite3.Connection,
        rows: list[dict],
        *,
        replace_days: set[str],
    ) -> dict[str, int]:
        self._ensure_ssp_raw_table(conn)
        clean_days = sorted(str(day or "").strip() for day in replace_days if str(day or "").strip())
        if not clean_days:
            raise ValueError("replace_days must not be empty")
        placeholders = ", ".join("?" for _ in clean_days)
        deleted = conn.execute(f"DELETE FROM ssp_raw WHERE date IN ({placeholders})", tuple(clean_days)).rowcount
        base_row = conn.execute("SELECT COALESCE(MAX(row_order), -1) + 1 FROM ssp_raw").fetchone()
        base_order = int((base_row or [0])[0] or 0)
        now = _now()
        sorted_rows = sorted(
            rows,
            key=lambda row: (
                str(row.get("date") or row.get("ts") or ""),
                str(row.get("ts") or ""),
                str(row.get("supplier_name") or ""),
                str(row.get("site_name") or ""),
                str(row.get("placement_name") or ""),
                int(row.get("row_order") or 0),
            ),
        )
        for idx, row in enumerate(sorted_rows):
            self._insert_ssp_raw_row(conn, row_order=base_order + idx, row=row, now=now)
        self._save_ssp_raw_performance_facts(
            conn,
            sorted_rows,
            now,
            padding_scope="including_padding",
            pb=0,
            replace_days=set(clean_days),
        )
        total_row = conn.execute("SELECT COUNT(1) FROM ssp_raw").fetchone()
        return {
            "deleted_row_count": int(deleted or 0),
            "inserted_row_count": len(sorted_rows),
            "total_row_count": int((total_row or [0])[0] or 0),
        }

    def replace_ssp_raw_rows(self, rows: list[dict]) -> int:
        with self.connect() as conn:
            changed = self.save_ssp_raw_rows(conn, rows)
            conn.commit()
            return changed

    def backfill_ssp_performance_facts(self) -> dict[str, object]:
        with self.connect() as conn:
            self._ensure_ssp_raw_table(conn)
            self._ensure_ssp_ad_group_monitor_tables(conn)
            self._ensure_ssp_performance_tables(conn)
            raw_rows = [
                dict(zip(SSP_RAW_COLUMNS, raw))
                for raw in conn.execute(
                    f"""
                    SELECT {", ".join(SSP_RAW_COLUMNS)}
                    FROM ssp_raw
                    ORDER BY row_order ASC
                    """
                ).fetchall()
            ]
            ad_group_columns = ["run_id", *SSP_AD_GROUP_METRIC_COLUMNS]
            ad_group_rows = [
                dict(zip(ad_group_columns, raw))
                for raw in conn.execute(
                    f"""
                    SELECT {", ".join(ad_group_columns)}
                    FROM ssp_ad_group_daily_metrics
                    ORDER BY date ASC, zone_group_id ASC, zone_id ASC
                    """
                ).fetchall()
            ]
            deleted_placement = conn.execute(
                "DELETE FROM ssp_performance_facts WHERE dataset = ? AND padding_scope = ?",
                ("placement_hourly", "including_padding"),
            ).rowcount
            deleted_ad_group = conn.execute(
                "DELETE FROM ssp_performance_facts WHERE dataset = ? AND padding_scope = ?",
                ("ad_group_daily", "excluding_padding"),
            ).rowcount
            now = _now()
            for row in raw_rows:
                self._insert_ssp_performance_fact(
                    conn,
                    {
                        "dataset": "placement_hourly",
                        "time_grain": "hourly",
                        "padding_scope": "including_padding",
                        "pb": 0,
                        "source": row.get("source"),
                        "ts": row.get("ts"),
                        "date": row.get("date"),
                        "hour": row.get("hour"),
                        "placement_id": row.get("placement_id"),
                        "placement_name": row.get("placement_name"),
                        "supplier_id": row.get("supplier_id"),
                        "supplier_name": row.get("supplier_name"),
                        "site_id": row.get("site_id"),
                        "site_name": row.get("site_name"),
                        "request": row.get("request"),
                        "impression": row.get("impression"),
                        "clicks": row.get("clicks"),
                        "revenue": row.get("revenue"),
                        "dsp_amount": row.get("dsp_amount"),
                        "profit": row.get("revenue"),
                        "advertiser_mu": row.get("dsp_amount"),
                    },
                    now,
                )
            for row in ad_group_rows:
                self._insert_ssp_performance_fact(
                    conn,
                    {
                        "dataset": "ad_group_daily",
                        "time_grain": "daily",
                        "padding_scope": "excluding_padding",
                        "pb": 1,
                        "run_id": row.get("run_id"),
                        "source": row.get("source"),
                        "date": row.get("date"),
                        "placement_id": row.get("zone_id"),
                        "placement_name": row.get("zone_name"),
                        "zone_group_id": row.get("zone_group_id"),
                        "zone_group_name": row.get("zone_group_name"),
                        "ad_format": row.get("ad_format"),
                        "price_tier": row.get("price_tier"),
                        "request": row.get("request"),
                        "impression": row.get("impress"),
                        "clicks": row.get("click"),
                        "revenue": row.get("profit"),
                        "dsp_amount": row.get("advertiser_mu"),
                        "active_view": row.get("active_view"),
                        "active_view_rate": row.get("active_view_rate"),
                        "ctr": row.get("ctr"),
                        "ecpm": row.get("ecpm"),
                        "ecpc": row.get("ecpc"),
                        "invalid_impress": row.get("invalid_impress"),
                        "invalid_click": row.get("invalid_click"),
                        "profit": row.get("profit"),
                        "site_mu": row.get("site_mu"),
                        "advertiser_mu": row.get("advertiser_mu"),
                        "dsp_ecpm": row.get("dsp_ecpm"),
                        "dsp_ecpc": row.get("dsp_ecpc"),
                    },
                    now,
                )
            conn.commit()
        return {
            "status": "ok",
            "workflow": "ssp",
            "source_ssp_raw_row_count": len(raw_rows),
            "source_ad_group_row_count": len(ad_group_rows),
            "placement_fact_row_count": len(raw_rows),
            "ad_group_fact_row_count": len(ad_group_rows),
            "deleted_placement_fact_row_count": max(0, int(deleted_placement or 0)),
            "deleted_ad_group_fact_row_count": max(0, int(deleted_ad_group or 0)),
            "updated_at": now,
        }

    def replace_ssp_zone_group_memberships(
        self,
        *,
        group_id: int,
        group_name: str,
        zones: list[dict],
        source_updated_at: str = "",
    ) -> dict[str, object]:
        with self.connect() as conn:
            self._ensure_ssp_performance_tables(conn)
            now = _now()
            conn.execute("DELETE FROM ssp_zone_group_memberships WHERE group_id = ?", (int(group_id),))
            seen: set[int] = set()
            duplicate_count = 0
            for zone in zones:
                zone_id = _coerce_int(zone.get("zone_id", zone.get("id")))
                if zone_id <= 0:
                    continue
                if zone_id in seen:
                    duplicate_count += 1
                    continue
                seen.add(zone_id)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ssp_zone_group_memberships(
                      group_id, group_name, zone_id, zone_name, source_updated_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(group_id),
                        str(group_name or ""),
                        zone_id,
                        str(zone.get("zone_name", zone.get("name")) or ""),
                        str(source_updated_at or ""),
                        now,
                    ),
                )
            conn.commit()
        return {
            "group_id": int(group_id),
            "group_name": str(group_name or ""),
            "input_zone_count": len(zones),
            "zone_count": len(seen),
            "duplicate_count": duplicate_count,
            "source_updated_at": str(source_updated_at or ""),
            "updated_at": now,
        }

    def read_ssp_zone_group_membership(self, *, group_id: int) -> dict[str, object]:
        with self.connect() as conn:
            self._ensure_ssp_performance_tables(conn)
            rows = conn.execute(
                """
                SELECT group_id, group_name, zone_id, zone_name, source_updated_at, updated_at
                FROM ssp_zone_group_memberships
                WHERE group_id = ?
                ORDER BY zone_id ASC
                """,
                (int(group_id),),
            ).fetchall()
        if not rows:
            return {
                "group_id": int(group_id),
                "group_name": "",
                "zone_ids": set(),
                "zones": [],
                "source_updated_at": "",
                "updated_at": "",
            }
        zones = [
            {
                "zone_id": int(row[2] or 0),
                "zone_name": str(row[3] or ""),
            }
            for row in rows
        ]
        return {
            "group_id": int(rows[0][0] or group_id),
            "group_name": str(rows[0][1] or ""),
            "zone_ids": {int(row["zone_id"]) for row in zones},
            "zones": zones,
            "source_updated_at": str(rows[0][4] or ""),
            "updated_at": str(rows[0][5] or ""),
        }

    def read_ssp_performance_facts(
        self,
        *,
        dataset: str,
        padding_scope: str = "",
        start_day: str = "",
        end_day: str = "",
        zone_group_id: int | None = None,
    ) -> list[dict[str, object]]:
        with self.connect() as conn:
            self._ensure_ssp_performance_tables(conn)
            where_parts = ["dataset = ?"]
            params: list[object] = [str(dataset or "")]
            if padding_scope:
                where_parts.append("padding_scope = ?")
                params.append(str(padding_scope))
            if start_day:
                where_parts.append("date >= ?")
                params.append(str(start_day))
            if end_day:
                where_parts.append("date <= ?")
                params.append(str(end_day))
            if zone_group_id is not None:
                where_parts.append("zone_group_id = ?")
                params.append(int(zone_group_id))
            cur = conn.execute(
                f"""
                SELECT id, {", ".join(SSP_PERFORMANCE_COLUMNS)}, updated_at
                FROM ssp_performance_facts
                WHERE {" AND ".join(where_parts)}
                ORDER BY date ASC, hour ASC, zone_group_id ASC, placement_id ASC, id ASC
                """,
                tuple(params),
            )
            keys = ["id", *SSP_PERFORMANCE_COLUMNS, "updated_at"]
            return [dict(zip(keys, raw)) for raw in cur.fetchall()]

    def save_ssp_ad_group_report(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: str,
        zone_group_id: int,
        start_day: str,
        end_day: str,
        report_id: int,
        records_total: int,
        source: str,
        request_payload: dict,
        response_payload: dict,
        rows: list[dict],
    ) -> int:
        self._ensure_ssp_ad_group_monitor_tables(conn)
        now = _now()
        conn.execute(
            """
            INSERT OR REPLACE INTO ssp_ad_group_report_runs(
              run_id, zone_group_id, start_day, end_day, report_id, records_total,
              row_count, source, request_payload_json, response_payload_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                int(zone_group_id),
                str(start_day),
                str(end_day),
                int(report_id),
                int(records_total),
                len(rows),
                str(source or ""),
                json.dumps(request_payload, ensure_ascii=False, sort_keys=True, default=str),
                json.dumps(response_payload, ensure_ascii=False, sort_keys=True, default=str),
                now,
            ),
        )
        conn.execute(
            """
            DELETE FROM ssp_ad_group_daily_metrics
            WHERE zone_group_id = ? AND date >= ? AND date <= ?
            """,
            (int(zone_group_id), str(start_day), str(end_day)),
        )
        for row in rows:
            normalized: list[object] = []
            for col in SSP_AD_GROUP_METRIC_COLUMNS:
                value = row.get(col, "")
                if col in {"zone_group_id", "zone_id"}:
                    try:
                        normalized.append(int(value or 0))
                    except Exception:
                        normalized.append(0)
                elif col in {
                    "request",
                    "request_including_padding",
                    "request_excluding_padding",
                    "impress",
                    "impress_including_padding",
                    "impress_excluding_padding",
                    "active_view",
                    "active_view_rate",
                    "click",
                    "ctr",
                    "ecpm",
                    "ecpc",
                    "invalid_impress",
                    "invalid_click",
                    "profit",
                    "site_mu",
                    "advertiser_mu",
                    "dsp_ecpm",
                    "dsp_ecpc",
                }:
                    try:
                        normalized.append(float(value or 0.0))
                    except Exception:
                        normalized.append(0.0)
                else:
                    normalized.append(str(value or ""))
            columns_sql = ", ".join(["run_id", *SSP_AD_GROUP_METRIC_COLUMNS, "updated_at"])
            placeholders = ", ".join("?" for _ in range(len(SSP_AD_GROUP_METRIC_COLUMNS) + 2))
            conn.execute(
                f"INSERT OR REPLACE INTO ssp_ad_group_daily_metrics({columns_sql}) VALUES ({placeholders})",
                (run_id, *normalized, now),
            )
        self._save_ssp_ad_group_performance_facts(
            conn,
            run_id=run_id,
            zone_group_id=zone_group_id,
            start_day=start_day,
            end_day=end_day,
            rows=rows,
            now=now,
        )
        return len(rows)

    def save_monthly_report_rows(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: str,
        report_kind: str,
        start_day: str,
        end_day: str,
        report_id: int,
        records_total: int,
        source: str,
        pb: int,
        request_payload: dict,
        response_payload: dict,
        sum_row: dict,
        rows: list[dict],
    ) -> int:
        self._ensure_monthly_report_tables(conn)
        now = _now()
        conn.execute(
            """
            INSERT OR REPLACE INTO monthly_report_runs(
              run_id, source, report_kind, start_day, end_day, report_id, records_total,
              row_count, pb, request_payload_json, response_payload_json, sum_row_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                str(source or ""),
                str(report_kind or ""),
                str(start_day),
                str(end_day),
                int(report_id),
                int(records_total),
                len(rows),
                int(pb),
                json.dumps(request_payload, ensure_ascii=False, sort_keys=True, default=str),
                json.dumps(response_payload, ensure_ascii=False, sort_keys=True, default=str),
                json.dumps(sum_row, ensure_ascii=False, sort_keys=True, default=str),
                now,
            ),
        )
        months = sorted({str(row.get("month") or "") for row in rows if str(row.get("month") or "").strip()})
        for month in months:
            conn.execute("DELETE FROM monthly_report_rows WHERE month = ?", (month,))
            conn.execute("DELETE FROM monthly_chart_snapshots WHERE month = ?", (month,))
        for row in rows:
            normalized: list[object] = []
            for col in MONTHLY_REPORT_ROW_COLUMNS:
                value = row.get(col, "")
                if col in {"site_id", "zone_id"}:
                    try:
                        normalized.append(int(value or 0))
                    except Exception:
                        normalized.append(0)
                elif col in {
                    "request",
                    "request_including_padding",
                    "request_excluding_padding",
                    "impress",
                    "impress_including_padding",
                    "impress_excluding_padding",
                    "active_view",
                    "active_view_rate",
                    "click",
                    "ctr",
                    "ecpm",
                    "ecpc",
                    "invalid_impress",
                    "invalid_click",
                    "profit",
                    "site_mu",
                    "advertiser_mu",
                    "dsp_ecpm",
                    "dsp_ecpc",
                }:
                    try:
                        normalized.append(float(value or 0.0))
                    except Exception:
                        normalized.append(0.0)
                else:
                    normalized.append(str(value or ""))
            columns_sql = ", ".join(["run_id", *MONTHLY_REPORT_ROW_COLUMNS, "updated_at"])
            placeholders = ", ".join("?" for _ in range(len(MONTHLY_REPORT_ROW_COLUMNS) + 2))
            conn.execute(
                f"INSERT INTO monthly_report_rows({columns_sql}) VALUES ({placeholders})",
                (run_id, *normalized, now),
            )
        return len(rows)

    def read_monthly_report_rows(self, *, month: str) -> list[dict[str, object]]:
        with self.connect_monthly_report() as conn:
            self._ensure_monthly_report_tables(conn)
            cur = conn.execute(
                """
                SELECT id, run_id, source, month, data_time, site_id, site_name, zone_id,
                  zone_name, campaign_id, campaign_name, creative_size_id, media_quality,
                  ad_format, ad_format_rule, request,
                  request_including_padding, request_excluding_padding, impress,
                  impress_including_padding, impress_excluding_padding, active_view, active_view_rate,
                  click, ctr, ecpm, ecpc, invalid_impress, invalid_click, profit, site_mu,
                  advertiser_mu, dsp_ecpm, dsp_ecpc, updated_at
                FROM monthly_report_rows
                WHERE month = ?
                ORDER BY zone_id ASC, campaign_id ASC, creative_size_id ASC, id ASC
                """,
                (str(month),),
            )
            keys = [
                "id",
                "run_id",
                "source",
                "month",
                "data_time",
                "site_id",
                "site_name",
                "zone_id",
                "zone_name",
                "campaign_id",
                "campaign_name",
                "creative_size_id",
                "media_quality",
                "ad_format",
                "ad_format_rule",
                "request",
                "request_including_padding",
                "request_excluding_padding",
                "impress",
                "impress_including_padding",
                "impress_excluding_padding",
                "active_view",
                "active_view_rate",
                "click",
                "ctr",
                "ecpm",
                "ecpc",
                "invalid_impress",
                "invalid_click",
                "profit",
                "site_mu",
                "advertiser_mu",
                "dsp_ecpm",
                "dsp_ecpc",
                "updated_at",
            ]
            return [dict(zip(keys, raw)) for raw in cur.fetchall()]

    def backfill_monthly_report_zone_media_quality(
        self,
        conn: sqlite3.Connection,
        *,
        month: str,
        zone_rows: list[dict[str, object]],
    ) -> dict[str, int]:
        self._ensure_monthly_report_tables(conn)
        now = _now()
        normalized_month = str(month or "").strip()[:7]
        by_zone: dict[int, dict[str, object]] = {}
        for row in zone_rows:
            zone_id = _coerce_int(row.get("zone_id"))
            if zone_id <= 0:
                continue
            by_zone[zone_id] = {
                "site_id": _coerce_int(row.get("site_id")),
                "site_name": _text(row.get("site_name") or row.get("siteName")),
                "media_quality": _text(row.get("media_quality")),
            }
        updated = 0
        matched_zones = 0
        for zone_id, row in by_zone.items():
            changed = conn.execute(
                """
                UPDATE monthly_report_rows
                SET site_id = ?,
                    site_name = ?,
                    media_quality = ?,
                    updated_at = ?
                WHERE month = ?
                  AND zone_id = ?
                """,
                (
                    int(row["site_id"] or 0),
                    str(row["site_name"] or ""),
                    str(row["media_quality"] or ""),
                    now,
                    normalized_month,
                    int(zone_id),
                ),
            ).rowcount
            if changed:
                matched_zones += 1
                updated += int(changed or 0)
        return {
            "input_zone_count": len(by_zone),
            "matched_zone_count": matched_zones,
            "updated_row_count": updated,
        }

    def save_monthly_country_rows(self, conn: sqlite3.Connection, *, run_id: str, rows: list[dict]) -> int:
        self._ensure_monthly_report_tables(conn)
        months = sorted({str(row.get("month") or "") for row in rows if str(row.get("month") or "").strip()})
        for month in months:
            conn.execute("DELETE FROM monthly_country_rows WHERE month = ?", (month,))
            conn.execute("DELETE FROM monthly_chart_snapshots WHERE month = ?", (month,))
        now = _now()
        for row in rows:
            conn.execute(
                """
                INSERT INTO monthly_country_rows(
                  run_id, source, month, data_time, country, country_scope, zone_group_id, request, impress, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(run_id),
                    str(row.get("source") or ""),
                    str(row.get("month") or ""),
                    str(row.get("data_time") or ""),
                    str(row.get("country") or ""),
                    str(row.get("country_scope") or "total"),
                    int(row.get("zone_group_id") or 0),
                    float(row.get("request") or 0.0),
                    float(row.get("impress") or 0.0),
                    now,
                ),
            )
        return len(rows)

    def read_monthly_country_rows(self, *, month: str) -> list[dict[str, object]]:
        with self.connect_monthly_report() as conn:
            self._ensure_monthly_report_tables(conn)
            cur = conn.execute(
                """
                SELECT id, run_id, source, month, data_time, country, country_scope, zone_group_id, request, impress, updated_at
                FROM monthly_country_rows
                WHERE month = ?
                ORDER BY data_time ASC, country ASC, id ASC
                """,
                (str(month),),
            )
            keys = [
                "id",
                "run_id",
                "source",
                "month",
                "data_time",
                "country",
                "country_scope",
                "zone_group_id",
                "request",
                "impress",
                "updated_at",
            ]
            return [dict(zip(keys, raw)) for raw in cur.fetchall()]

    def read_latest_monthly_report_run(self, *, report_kind: str, month: str) -> dict[str, object] | None:
        with self.connect_monthly_report() as conn:
            self._ensure_monthly_report_tables(conn)
            raw = conn.execute(
                """
                SELECT run_id, source, report_kind, start_day, end_day, report_id, records_total, row_count, pb, created_at
                FROM monthly_report_runs
                WHERE report_kind = ? AND substr(start_day, 1, 7) <= ? AND substr(end_day, 1, 7) >= ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (str(report_kind), str(month), str(month)),
            ).fetchone()
        if not raw:
            return None
        return {
            "run_id": str(raw[0] or ""),
            "source": str(raw[1] or ""),
            "report_kind": str(raw[2] or ""),
            "start_day": str(raw[3] or ""),
            "end_day": str(raw[4] or ""),
            "report_id": int(raw[5] or 0),
            "records_total": int(raw[6] or 0),
            "row_count": int(raw[7] or 0),
            "pb": int(raw[8] or 0),
            "created_at": str(raw[9] or ""),
        }

    def replace_monthly_zone_group(self, *, group_id: int, group_name: str, zone_ids: list[int]) -> dict[str, object]:
        normalized_ids = sorted({int(zone_id) for zone_id in zone_ids if int(zone_id) > 0})
        now = _now()
        with self.connect_monthly_report() as conn:
            self._ensure_monthly_report_tables(conn)
            conn.execute("DELETE FROM monthly_zone_groups WHERE group_id = ?", (int(group_id),))
            matched_zone_count = 0
            for zone_id in normalized_ids:
                raw = conn.execute(
                    """
                    SELECT zone_name
                    FROM monthly_report_rows
                    WHERE zone_id = ? AND zone_name != ''
                    ORDER BY month DESC, id DESC
                    LIMIT 1
                    """,
                    (zone_id,),
                ).fetchone()
                zone_name = str(raw[0] or "") if raw else ""
                if zone_name:
                    matched_zone_count += 1
                conn.execute(
                    """
                    INSERT OR REPLACE INTO monthly_zone_groups(group_id, group_name, zone_id, zone_name, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (int(group_id), str(group_name or ""), zone_id, zone_name, now),
                )
            conn.commit()
        return {
            "group_id": int(group_id),
            "group_name": str(group_name or ""),
            "zone_count": len(normalized_ids),
            "matched_zone_count": matched_zone_count,
            "updated_at": now,
        }

    def read_monthly_zone_group(self, *, group_id: int) -> dict[str, object]:
        with self.connect_monthly_report() as conn:
            self._ensure_monthly_report_tables(conn)
            rows = conn.execute(
                """
                SELECT group_id, group_name, zone_id, zone_name, updated_at
                FROM monthly_zone_groups
                WHERE group_id = ?
                ORDER BY zone_id ASC
                """,
                (int(group_id),),
            ).fetchall()
        if not rows:
            return {
                "group_id": int(group_id),
                "group_name": "",
                "zone_ids": set(),
                "zones": [],
                "updated_at": "",
            }
        zones = [
            {
                "zone_id": int(row[2] or 0),
                "zone_name": str(row[3] or ""),
            }
            for row in rows
        ]
        return {
            "group_id": int(rows[0][0] or group_id),
            "group_name": str(rows[0][1] or ""),
            "zone_ids": {int(row["zone_id"]) for row in zones},
            "zones": zones,
            "updated_at": str(rows[0][4] or ""),
        }

    def save_monthly_chart_snapshot(
        self,
        *,
        snapshot_id: str,
        chart_key: str,
        month: str,
        start_day: str,
        end_day: str,
        source_run_id: str,
        payload: dict[str, object],
    ) -> None:
        with self.connect_monthly_report() as conn:
            self._ensure_monthly_report_tables(conn)
            conn.execute(
                """
                INSERT OR REPLACE INTO monthly_chart_snapshots(
                  snapshot_id, chart_key, month, start_day, end_day, source_run_id, payload_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    chart_key,
                    month,
                    start_day,
                    end_day,
                    source_run_id,
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str),
                    _now(),
                ),
            )
            conn.commit()

    def read_ssp_ad_group_metrics(
        self,
        *,
        zone_group_id: int,
        start_day: str,
        end_day: str,
    ) -> list[dict[str, object]]:
        with self.connect() as conn:
            return self.read_ssp_ad_group_metrics_in_tx(
                conn,
                zone_group_id=zone_group_id,
                start_day=start_day,
                end_day=end_day,
            )

    def read_ssp_ad_group_metrics_for_groups(
        self,
        *,
        zone_group_ids: list[int],
        start_day: str,
        end_day: str,
    ) -> list[dict[str, object]]:
        with self.connect() as conn:
            self._ensure_ssp_ad_group_monitor_tables(conn)
            normalized_ids = [int(item) for item in zone_group_ids if int(item or 0) > 0]
            if not normalized_ids:
                return []
            placeholders = ", ".join("?" for _ in normalized_ids)
            cur = conn.execute(
                f"""
                SELECT id, run_id, source, zone_group_id, zone_group_name, ad_format, price_tier,
                  date, zone_id, zone_name, request, impress, active_view, active_view_rate,
                  click, ctr, ecpm, ecpc, invalid_impress, invalid_click, profit, site_mu,
                  advertiser_mu, dsp_ecpm, dsp_ecpc, updated_at
                FROM ssp_ad_group_daily_metrics
                WHERE zone_group_id IN ({placeholders}) AND date >= ? AND date <= ?
                ORDER BY date DESC, zone_group_id ASC, request DESC, zone_id ASC
                """,
                (*normalized_ids, str(start_day), str(end_day)),
            )
            keys = [
                "id",
                "run_id",
                "source",
                "zone_group_id",
                "zone_group_name",
                "ad_format",
                "price_tier",
                "date",
                "zone_id",
                "zone_name",
                "request",
                "impress",
                "active_view",
                "active_view_rate",
                "click",
                "ctr",
                "ecpm",
                "ecpc",
                "invalid_impress",
                "invalid_click",
                "profit",
                "site_mu",
                "advertiser_mu",
                "dsp_ecpm",
                "dsp_ecpc",
                "updated_at",
            ]
            return [dict(zip(keys, raw)) for raw in cur.fetchall()]

    def read_latest_ssp_ad_group_runs(
        self,
        *,
        zone_group_ids: list[int],
    ) -> list[dict[str, object]]:
        with self.connect() as conn:
            self._ensure_ssp_ad_group_monitor_tables(conn)
            normalized_ids = [int(item) for item in zone_group_ids if int(item or 0) > 0]
            if not normalized_ids:
                return []
            placeholders = ", ".join("?" for _ in normalized_ids)
            cur = conn.execute(
                f"""
                SELECT r.run_id, r.zone_group_id, r.start_day, r.end_day, r.report_id,
                  r.records_total, r.row_count, r.source, r.created_at
                FROM ssp_ad_group_report_runs r
                JOIN (
                  SELECT zone_group_id, MAX(created_at) AS latest_created_at
                  FROM ssp_ad_group_report_runs
                  WHERE zone_group_id IN ({placeholders})
                  GROUP BY zone_group_id
                ) latest
                  ON latest.zone_group_id = r.zone_group_id
                 AND latest.latest_created_at = r.created_at
                ORDER BY r.zone_group_id ASC
                """,
                tuple(normalized_ids),
            )
            return [
                {
                    "run_id": str(raw[0] or ""),
                    "zone_group_id": int(raw[1] or 0),
                    "start_day": str(raw[2] or ""),
                    "end_day": str(raw[3] or ""),
                    "report_id": int(raw[4] or 0),
                    "records_total": int(raw[5] or 0),
                    "row_count": int(raw[6] or 0),
                    "source": str(raw[7] or ""),
                    "created_at": str(raw[8] or ""),
                }
                for raw in cur.fetchall()
            ]

    def read_ssp_ad_group_metrics_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        zone_group_id: int,
        start_day: str,
        end_day: str,
    ) -> list[dict[str, object]]:
        self._ensure_ssp_ad_group_monitor_tables(conn)
        cur = conn.execute(
            """
            SELECT id, run_id, source, zone_group_id, zone_group_name, ad_format, price_tier,
              date, zone_id, zone_name, request, impress, active_view, active_view_rate,
              click, ctr, ecpm, ecpc, invalid_impress, invalid_click, profit, site_mu,
              advertiser_mu, dsp_ecpm, dsp_ecpc, updated_at
            FROM ssp_ad_group_daily_metrics
            WHERE zone_group_id = ? AND date >= ? AND date <= ?
            ORDER BY date DESC, request DESC, zone_id ASC
            """,
            (int(zone_group_id), str(start_day), str(end_day)),
        )
        keys = [
            "id",
            "run_id",
            "source",
            "zone_group_id",
            "zone_group_name",
            "ad_format",
            "price_tier",
            "date",
            "zone_id",
            "zone_name",
            "request",
            "impress",
            "active_view",
            "active_view_rate",
            "click",
            "ctr",
            "ecpm",
            "ecpc",
            "invalid_impress",
            "invalid_click",
            "profit",
            "site_mu",
            "advertiser_mu",
            "dsp_ecpm",
            "dsp_ecpc",
            "updated_at",
        ]
        return [dict(zip(keys, raw)) for raw in cur.fetchall()]

    def read_latest_ssp_ad_group_run(
        self,
        *,
        zone_group_id: int,
    ) -> dict[str, object] | None:
        with self.connect() as conn:
            self._ensure_ssp_ad_group_monitor_tables(conn)
            raw = conn.execute(
                """
                SELECT run_id, zone_group_id, start_day, end_day, report_id, records_total, row_count, source, created_at
                FROM ssp_ad_group_report_runs
                WHERE zone_group_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (int(zone_group_id),),
            ).fetchone()
        if not raw:
            return None
        return {
            "run_id": str(raw[0] or ""),
            "zone_group_id": int(raw[1] or 0),
            "start_day": str(raw[2] or ""),
            "end_day": str(raw[3] or ""),
            "report_id": int(raw[4] or 0),
            "records_total": int(raw[5] or 0),
            "row_count": int(raw[6] or 0),
            "source": str(raw[7] or ""),
            "created_at": str(raw[8] or ""),
        }

    def read_ssp_media_slots(self, runtime_env: str) -> list[dict]:
        with self.connect() as conn:
            return self.read_ssp_media_slots_in_tx(conn, runtime_env)

    def read_ssp_media_slots_in_tx(self, conn: sqlite3.Connection, runtime_env: str) -> list[dict]:
        self._ensure_ssp_media_slots_table(conn)
        cur = conn.execute(
            """
            SELECT
              id, runtime_env, category, slot_order, placement_id, placement_name,
              media_quality, need_call, target_fr, remark, media_target, is_active, created_at, updated_at
            FROM ssp_media_slots
            WHERE runtime_env = ?
            ORDER BY category ASC, slot_order ASC, id ASC
            """,
            (runtime_env,),
        )
        rows: list[dict] = []
        for raw in cur.fetchall():
            rows.append(
                {
                    "id": int(raw[0]),
                    "runtime_env": str(raw[1] or ""),
                    "category": str(raw[2] or ""),
                    "slot_order": int(raw[3] or 0),
                    "placement_id": str(raw[4] or ""),
                    "placement_name": str(raw[5] or ""),
                    "media_quality": str(raw[6] or ""),
                    "need_call": bool(int(raw[7] or 0)),
                    "target_fr": str(raw[8] or ""),
                    "remark": str(raw[9] or ""),
                    "media_target": float(raw[10] or 0.0),
                    "is_active": bool(int(raw[11] or 0)),
                    "created_at": str(raw[12] or ""),
                    "updated_at": str(raw[13] or ""),
                }
            )
        return rows

    def replace_ssp_media_slots(self, runtime_env: str, slots: list[dict]) -> int:
        with self.connect() as conn:
            written = self.replace_ssp_media_slots_in_tx(conn, runtime_env, slots)
            conn.commit()
            return written

    def replace_ssp_media_slots_in_tx(self, conn: sqlite3.Connection, runtime_env: str, slots: list[dict]) -> int:
        self._ensure_ssp_media_slots_table(conn)
        conn.execute("DELETE FROM ssp_media_slots WHERE runtime_env = ?", (runtime_env,))
        now = _now()
        written = 0
        by_category: dict[str, list[dict]] = {}
        for item in slots:
            if not isinstance(item, dict):
                continue
            category = str(item.get("category") or "").strip()
            by_category.setdefault(category, []).append(item)
        for category, raw_slots in by_category.items():
            for idx, raw_slot in enumerate(raw_slots):
                slot = normalize_ssp_media_slot(raw_slot, fallback_category=category, fallback_order=idx)
                if not str(slot.get("category") or "").strip():
                    continue
                conn.execute(
                    """
                    INSERT INTO ssp_media_slots(
                      runtime_env, category, slot_order, placement_id, placement_name,
                      media_quality, need_call, target_fr, remark,
                      media_target, is_active, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        runtime_env,
                        str(slot["category"]),
                        int(slot["slot_order"]),
                        str(slot["placement_id"]),
                        str(slot["placement_name"]),
                        str(slot.get("media_quality") or ""),
                        1 if bool(slot.get("need_call")) else 0,
                        str(slot.get("target_fr") or ""),
                        str(slot["remark"]),
                        float(slot["media_target"]),
                        1 if bool(slot["is_active"]) else 0,
                        now,
                        now,
                    ),
                )
                written += 1
        return written

    def resolve_ssp_media_demand_config(self, runtime_env: str, data_seed_root: Path) -> dict[str, object]:
        defaults = resolve_default_ssp_media_slots(self.project_root or Path("."), data_seed_root)
        db_slots = self.read_ssp_media_slots(runtime_env)
        if db_slots:
            default_slots = list(defaults["slots"])
            default_by_key = {
                (
                    str(item.get("category") or "").strip(),
                    str(item.get("placement_id") or "").strip(),
                ): item
                for item in default_slots
                if str(item.get("category") or "").strip() and str(item.get("placement_id") or "").strip()
            }
            default_by_order = {
                (
                    str(item.get("category") or "").strip(),
                    int(item.get("slot_order") or 0),
                ): item
                for item in default_slots
                if str(item.get("category") or "").strip()
            }
            slots = []
            for raw_slot in db_slots:
                default_slot = default_by_key.get(
                    (
                        str(raw_slot.get("category") or "").strip(),
                        str(raw_slot.get("placement_id") or "").strip(),
                    )
                ) or default_by_order.get(
                    (
                        str(raw_slot.get("category") or "").strip(),
                        int(raw_slot.get("slot_order") or 0),
                    )
                ) or {}
                slots.append(
                    normalize_ssp_media_slot(
                        {
                            **default_slot,
                            **raw_slot,
                            "media_quality": str(raw_slot.get("media_quality") or default_slot.get("media_quality") or ""),
                            "need_call": raw_slot.get("need_call", default_slot.get("need_call", False)),
                            "target_fr": str(raw_slot.get("target_fr") or default_slot.get("target_fr") or ""),
                            "remark": str(raw_slot.get("remark") or default_slot.get("remark") or ""),
                            "estimated_request_0722": raw_slot.get("media_target", default_slot.get("media_target", 0.0)),
                        },
                        fallback_category=str(raw_slot.get("category") or ""),
                        fallback_order=int(raw_slot.get("slot_order") or 0),
                    )
                )
        else:
            slots = list(defaults["slots"])
        return {
            "runtime_env": runtime_env,
            "categories": list(defaults["categories"]),
            "slots": slots,
            "defaults_source": str(defaults["defaults_source"]),
            "template_path": str(defaults["template_path"]),
            "group_overrides_path": str(defaults["group_overrides_path"]),
            "storage_source": "db" if db_slots else "defaults",
        }

    def list_ssp_sources_in_tx(self, conn: sqlite3.Connection) -> list[str]:
        self._ensure_ssp_raw_table(conn)
        cur = conn.execute(
            """
            SELECT DISTINCT source
            FROM ssp_raw
            WHERE source != ''
            ORDER BY source ASC
            """
        )
        return [str(raw[0] or "") for raw in cur.fetchall() if str(raw[0] or "").strip()]

    def query_ssp_media_matrix_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        placement_ids: list[str],
        sources: list[str] | None,
        start_date: str,
        end_date: str,
    ) -> list[dict[str, object]]:
        self._ensure_ssp_raw_table(conn)
        self._ensure_ssp_performance_tables(conn)
        normalized_placement_ids = [int(pid) for pid in placement_ids if str(pid).strip().isdigit()]
        if not normalized_placement_ids or not start_date or not end_date:
            return []

        placement_filter = f"placement_id IN ({', '.join('?' for _ in normalized_placement_ids)})"
        raw_where_parts = [
            placement_filter,
            "date >= ?",
            "date <= ?",
        ]
        metric_where_parts = [
            "dataset = ?",
            "padding_scope = ?",
            placement_filter,
            "date >= ?",
            "date <= ?",
        ]
        raw_params: list[object] = [*normalized_placement_ids, start_date, end_date]
        metric_params: list[object] = [
            "placement_hourly",
            "excluding_padding",
            *normalized_placement_ids,
            start_date,
            end_date,
        ]
        if sources:
            normalized_sources = [str(item).strip() for item in sources if str(item).strip()]
            if normalized_sources:
                source_filter = f"source IN ({', '.join('?' for _ in normalized_sources)})"
                raw_where_parts.insert(0, source_filter)
                metric_where_parts.insert(0, source_filter)
                raw_params = [*normalized_sources, *raw_params]
                metric_params = [*normalized_sources, *metric_params]

        sql = f"""
        WITH included_request AS (
          SELECT
            date,
            placement_id,
            SUM(request) AS request_all,
            SUM(CASE WHEN hour >= 7 AND hour <= 22 THEN request ELSE 0 END) AS request_0722
          FROM ssp_raw
          WHERE {" AND ".join(raw_where_parts)}
          GROUP BY date, placement_id
        ),
        excluded_metrics AS (
          SELECT
            date,
            placement_id,
            SUM(impression) AS impression_all,
            SUM(clicks) AS clicks_all,
            SUM(revenue) AS revenue_all,
            SUM(dsp_amount) AS dsp_amount_all,
            SUM(CASE WHEN hour >= 7 AND hour <= 22 THEN impression ELSE 0 END) AS impression_0722,
            SUM(CASE WHEN hour >= 7 AND hour <= 22 THEN clicks ELSE 0 END) AS clicks_0722,
            SUM(CASE WHEN hour >= 7 AND hour <= 22 THEN revenue ELSE 0 END) AS revenue_0722,
            SUM(CASE WHEN hour >= 7 AND hour <= 22 THEN dsp_amount ELSE 0 END) AS dsp_amount_0722
          FROM ssp_performance_facts
          WHERE {" AND ".join(metric_where_parts)}
          GROUP BY date, placement_id
        )
        SELECT
          included_request.date,
          included_request.placement_id,
          included_request.request_all,
          COALESCE(excluded_metrics.impression_all, 0.0) AS impression_all,
          COALESCE(excluded_metrics.clicks_all, 0.0) AS clicks_all,
          COALESCE(excluded_metrics.revenue_all, 0.0) AS revenue_all,
          COALESCE(excluded_metrics.dsp_amount_all, 0.0) AS dsp_amount_all,
          included_request.request_0722,
          COALESCE(excluded_metrics.impression_0722, 0.0) AS impression_0722,
          COALESCE(excluded_metrics.clicks_0722, 0.0) AS clicks_0722,
          COALESCE(excluded_metrics.revenue_0722, 0.0) AS revenue_0722,
          COALESCE(excluded_metrics.dsp_amount_0722, 0.0) AS dsp_amount_0722
        FROM included_request
        LEFT JOIN excluded_metrics
          ON excluded_metrics.date = included_request.date
         AND excluded_metrics.placement_id = included_request.placement_id
        ORDER BY included_request.date DESC, included_request.placement_id ASC
        """
        cur = conn.execute(sql, tuple([*raw_params, *metric_params]))
        rows: list[dict[str, object]] = []
        for raw in cur.fetchall():
            rows.append(
                {
                    "date": str(raw[0] or ""),
                    "placement_id": str(int(raw[1] or 0)),
                    "request_all": float(raw[2] or 0.0),
                    "impression_all": float(raw[3] or 0.0),
                    "clicks_all": float(raw[4] or 0.0),
                    "revenue_all": float(raw[5] or 0.0),
                    "dsp_amount_all": float(raw[6] or 0.0),
                    "request_0722": float(raw[7] or 0.0),
                    "impression_0722": float(raw[8] or 0.0),
                    "clicks_0722": float(raw[9] or 0.0),
                    "revenue_0722": float(raw[10] or 0.0),
                    "dsp_amount_0722": float(raw[11] or 0.0),
                }
            )
        return rows

    def resolve_ssp_media_demand_view(
        self,
        *,
        runtime_env: str,
        data_seed_root: Path,
        category: str,
        source: str,
        start_date: str,
        end_date: str,
        scope_mode: str,
        day_limit: int,
        threshold: float,
        only_unmet: bool,
    ) -> dict[str, object]:
        config = self.resolve_ssp_media_demand_config(runtime_env, data_seed_root)
        categories = [str(item or "").strip() for item in list(config.get("categories") or []) if str(item or "").strip()]
        effective_category = category if category in categories else (categories[0] if categories else "")
        effective_source = str(source or "").strip() or "__all__"
        with self.connect() as conn:
            source_options = self.list_ssp_sources_in_tx(conn)
            if effective_source != "__all__" and effective_source not in source_options:
                effective_source = "__all__"
            category_slots = [
                slot for slot in list(config.get("slots") or [])
                if str(slot.get("category") or "").strip() == effective_category
            ]
            placement_ids = [str(slot.get("placement_id") or "").strip() for slot in category_slots]
            matrix_rows = self.query_ssp_media_matrix_in_tx(
                conn,
                placement_ids=placement_ids,
                sources=[] if effective_source == "__all__" else [effective_source],
                start_date=start_date,
                end_date=end_date,
            )
        view = build_ssp_media_demand_view(
            categories=categories,
            slots=list(config.get("slots") or []),
            matrix_rows=matrix_rows,
            source_options=source_options,
            active_source=effective_source,
            active_category=effective_category,
            scope_mode=scope_mode,
            day_limit=day_limit,
            threshold=threshold,
            only_unmet=only_unmet,
        )
        return view

    def apply_modifications(self, conn: sqlite3.Connection, workflow: str, updates: list[dict]) -> int:
        self._ensure_tables(conn)
        changed = 0
        now = _now()
        for item in updates:
            row_order = int(item.get("row_order", -1))
            column = str(item.get("column", ""))
            value = str(item.get("value", ""))
            if row_order < 0:
                continue
            if column not in self.modify_allowed_columns:
                raise ValueError(f"不允許修改欄位: {column}")
            cursor = conn.execute(
                f"UPDATE canonical_raw SET {column} = ?, updated_at = ? WHERE workflow = ? AND row_order = ?",
                (value, now, workflow, row_order),
            )
            if int(cursor.rowcount or 0) <= 0:
                raise LookupError(f"找不到可修改的 canonical row: workflow={workflow}, row_order={row_order}")
            changed += int(cursor.rowcount or 0)
        return changed

    def insert_override_adjustments(
        self,
        conn: sqlite3.Connection,
        *,
        workflow: str,
        updates: list[dict],
        template_version: str,
        rule_version: str,
        run_id: str,
    ) -> int:
        now = _now()
        written = 0
        for item in updates:
            row_order = int(item.get("row_order", -1))
            column = str(item.get("column", ""))
            value = str(item.get("value", ""))
            if row_order < 0:
                continue
            detail_payload = {
                "source": "modify",
                "row_order": row_order,
                "column": column,
                "template_version": template_version,
                "rule_version": rule_version,
                "run_id": run_id,
            }
            conn.execute(
                """
                INSERT INTO overrides_adjustments(
                  workflow, target_type, target_key, override_value, detail_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    workflow,
                    "manual_field",
                    f"row:{row_order}:{column}",
                    value,
                    json.dumps(detail_payload, ensure_ascii=False),
                    now,
                ),
            )
            written += 1
        return written

    def read_canonical_rows(self, workflow: str) -> list[dict]:
        with self.connect() as conn:
            self._ensure_tables(conn)
            return self.read_canonical_rows_in_tx(conn, workflow)

    def read_monthly_p4_targets_in_tx(self, conn: sqlite3.Connection, target_year: int) -> list[dict]:
        self._ensure_monthly_p4_tables(conn)
        rows: list[dict] = []
        for row in conn.execute(
            """
            SELECT item_key, month_index, target_value, label, sort_order
            FROM monthly_p4_targets
            WHERE target_year = ?
            ORDER BY sort_order ASC, item_key ASC, month_index ASC
            """,
            (target_year,),
        ).fetchall():
            rows.append(
                {
                    "item_key": str(row[0] or ""),
                    "month_index": int(row[1] or 0),
                    "target_value": float(row[2] or 0.0),
                    "label": str(row[3] or ""),
                    "sort_order": int(row[4] or 0),
                }
            )
        return rows

    def read_monthly_p4_manual_inputs_in_tx(self, conn: sqlite3.Connection, months: list[str]) -> dict[str, dict[str, float]]:
        self._ensure_monthly_p4_tables(conn)
        if not months:
            return {}
        placeholders = ", ".join("?" for _ in months)
        out: dict[str, dict[str, float]] = {month: {} for month in months}
        for row in conn.execute(
            f"""
            SELECT month, input_key, input_value
            FROM monthly_p4_manual_inputs
            WHERE month IN ({placeholders})
            ORDER BY month ASC, input_key ASC
            """,
            tuple(months),
        ).fetchall():
            month = str(row[0] or "")
            key = str(row[1] or "")
            if month and key:
                out.setdefault(month, {})[key] = float(row[2] or 0.0)
        return out

    def read_monthly_p4_test_inputs_in_tx(self, conn: sqlite3.Connection, months: list[str], test_id: str = "default") -> dict[str, dict[str, float]]:
        self._ensure_monthly_p4_test_tables(conn)
        if not months:
            return {}
        placeholders = ", ".join("?" for _ in months)
        out: dict[str, dict[str, float]] = {month: {} for month in months}
        for row in conn.execute(
            f"""
            SELECT month, input_key, input_value
            FROM monthly_p4_test_inputs
            WHERE test_id = ? AND month IN ({placeholders})
            ORDER BY month ASC, input_key ASC
            """,
            (test_id, *tuple(months)),
        ).fetchall():
            month = str(row[0] or "")
            key = str(row[1] or "")
            if month and key:
                out.setdefault(month, {})[key] = float(row[2] or 0.0)
        return out

    def replace_monthly_p4_manual_inputs_in_tx(self, conn: sqlite3.Connection, month: str, inputs: dict[str, object]) -> int:
        self._ensure_monthly_p4_tables(conn)
        now = _now()
        written = 0
        for key, value in inputs.items():
            key_text = str(key or "").strip()
            if not key_text:
                continue
            try:
                number = float(value or 0.0)
            except Exception:
                number = 0.0
            conn.execute(
                """
                INSERT INTO monthly_p4_manual_inputs(month, input_key, input_value, note, updated_at)
                VALUES (?, ?, ?, '', ?)
                ON CONFLICT(month, input_key)
                DO UPDATE SET input_value=excluded.input_value, updated_at=excluded.updated_at
                """,
                (month, key_text, number, now),
            )
            written += 1
        return written

    def read_monthly_p4_closed_metrics_in_tx(
        self,
        conn: sqlite3.Connection,
        months: list[str],
        metric_keys: list[str] | None = None,
    ) -> dict[str, dict[str, dict[str, object]]]:
        self._ensure_monthly_p4_tables(conn)
        month_keys = [str(month or "").strip() for month in months if str(month or "").strip()]
        if not month_keys:
            return {}
        month_placeholders = ", ".join("?" for _ in month_keys)
        params: list[object] = list(month_keys)
        metric_filter = ""
        if metric_keys:
            clean_metric_keys = [str(key or "").strip() for key in metric_keys if str(key or "").strip()]
            if clean_metric_keys:
                metric_placeholders = ", ".join("?" for _ in clean_metric_keys)
                metric_filter = f" AND metric_key IN ({metric_placeholders})"
                params.extend(clean_metric_keys)
        out: dict[str, dict[str, dict[str, object]]] = {month: {} for month in month_keys}
        for row in conn.execute(
            f"""
            SELECT month, metric_key, metric_value, source, source_file, source_cell, source_payload_json, closed_at
            FROM monthly_p4_closed_metrics
            WHERE month IN ({month_placeholders}){metric_filter}
            ORDER BY month ASC, metric_key ASC
            """,
            tuple(params),
        ).fetchall():
            month = str(row[0] or "")
            metric_key = str(row[1] or "")
            payload: dict[str, object] = {}
            try:
                parsed = json.loads(str(row[6] or "{}"))
                if isinstance(parsed, dict):
                    payload = parsed
            except Exception:
                payload = {}
            out.setdefault(month, {})[metric_key] = {
                "month": month,
                "metricKey": metric_key,
                "value": float(row[2] or 0.0),
                "source": str(row[3] or ""),
                "sourceFile": str(row[4] or ""),
                "sourceCell": str(row[5] or ""),
                "payload": payload,
                "closedAt": str(row[7] or ""),
            }
        return out

    def replace_monthly_p4_closed_metrics_in_tx(
        self,
        conn: sqlite3.Connection,
        month: str,
        metrics: dict[str, dict[str, object]],
    ) -> int:
        self._ensure_monthly_p4_tables(conn)
        month_text = str(month or "").strip()
        now = _now()
        written = 0
        for metric_key, metric in metrics.items():
            key_text = str(metric_key or "").strip()
            if not month_text or not key_text:
                continue
            try:
                number = float(metric.get("value") or 0.0)
            except Exception:
                number = 0.0
            payload = metric.get("payload")
            payload_json = json.dumps(payload if isinstance(payload, dict) else {}, ensure_ascii=False, sort_keys=True)
            conn.execute(
                """
                INSERT INTO monthly_p4_closed_metrics(
                  month, metric_key, metric_value, source, source_file, source_cell, source_payload_json, closed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(month, metric_key)
                DO UPDATE SET
                  metric_value=excluded.metric_value,
                  source=excluded.source,
                  source_file=excluded.source_file,
                  source_cell=excluded.source_cell,
                  source_payload_json=excluded.source_payload_json,
                  closed_at=excluded.closed_at
                """,
                (
                    month_text,
                    key_text,
                    number,
                    str(metric.get("source") or ""),
                    str(metric.get("sourceFile") or metric.get("source_file") or ""),
                    str(metric.get("sourceCell") or metric.get("source_cell") or ""),
                    payload_json,
                    now,
                ),
            )
            written += 1
        return written

    def replace_monthly_p4_test_inputs_in_tx(self, conn: sqlite3.Connection, month: str, inputs: dict[str, object], test_id: str = "default") -> int:
        self._ensure_monthly_p4_test_tables(conn)
        now = _now()
        written = 0
        for key, value in inputs.items():
            key_text = str(key or "").strip()
            if not key_text:
                continue
            try:
                number = float(value or 0.0)
            except Exception:
                number = 0.0
            conn.execute(
                """
                INSERT INTO monthly_p4_test_inputs(test_id, month, input_key, input_value, note, updated_at)
                VALUES (?, ?, ?, ?, '', ?)
                ON CONFLICT(test_id, month, input_key)
                DO UPDATE SET input_value=excluded.input_value, updated_at=excluded.updated_at
                """,
                (test_id, month, key_text, number, now),
            )
            written += 1
        return written

    def read_monthly_p4_test_templates_in_tx(self, conn: sqlite3.Connection, test_id: str = "default") -> dict[str, dict[str, object]]:
        self._ensure_monthly_p4_test_tables(conn)
        out: dict[str, dict[str, object]] = {}
        rows = conn.execute(
            """
            SELECT template_kind, original_filename, stored_path, file_size, sheet_names_json, snapshot_json, updated_at
            FROM monthly_p4_test_templates
            WHERE test_id = ?
            ORDER BY template_kind ASC
            """,
            (test_id,),
        ).fetchall()
        for row in rows:
            try:
                sheet_names = json.loads(str(row[4] or "[]"))
            except json.JSONDecodeError:
                sheet_names = []
            try:
                snapshot = json.loads(str(row[5] or "{}"))
            except json.JSONDecodeError:
                snapshot = {}
            out[str(row[0] or "")] = {
                "kind": str(row[0] or ""),
                "filename": str(row[1] or ""),
                "storedPath": str(row[2] or ""),
                "fileSize": int(row[3] or 0),
                "sheetNames": sheet_names if isinstance(sheet_names, list) else [],
                "snapshot": snapshot if isinstance(snapshot, dict) else {},
                "updatedAt": str(row[6] or ""),
            }
        return out

    def replace_monthly_p4_test_template_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        test_id: str,
        template_kind: str,
        original_filename: str,
        stored_path: str,
        file_size: int,
        sheet_names: list[str],
        snapshot: dict[str, object] | None = None,
    ) -> None:
        self._ensure_monthly_p4_test_tables(conn)
        conn.execute(
            """
            INSERT INTO monthly_p4_test_templates(
              test_id, template_kind, original_filename, stored_path, file_size, sheet_names_json, snapshot_json, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(test_id, template_kind)
            DO UPDATE SET
              original_filename=excluded.original_filename,
              stored_path=excluded.stored_path,
              file_size=excluded.file_size,
              sheet_names_json=excluded.sheet_names_json,
              snapshot_json=excluded.snapshot_json,
              updated_at=excluded.updated_at
            """,
            (
                test_id,
                template_kind,
                original_filename,
                stored_path,
                int(file_size),
                json.dumps(sheet_names, ensure_ascii=False),
                json.dumps(snapshot or {}, ensure_ascii=False),
                _now(),
            ),
        )

    def read_ssp_raw_rows(self) -> list[dict]:
        with self.connect() as conn:
            return self.read_ssp_raw_rows_in_tx(conn)

    def read_ssp_raw_rows_in_tx(self, conn: sqlite3.Connection) -> list[dict]:
        self._ensure_ssp_raw_table(conn)
        cur = conn.execute(
            "SELECT row_order, " + ", ".join(SSP_RAW_COLUMNS) + ", updated_at FROM ssp_raw ORDER BY row_order ASC"
        )
        return self._hydrate_ssp_raw_rows(cur.fetchall())

    def read_ssp_raw_rows_for_period_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        start_day: str,
        end_day: str,
    ) -> list[dict]:
        self._ensure_ssp_raw_table(conn)
        start = str(start_day or "").strip()
        end = str(end_day or "").strip()
        if not start or not end:
            return self.read_ssp_raw_rows_in_tx(conn)
        cur = conn.execute(
            "SELECT row_order, " + ", ".join(SSP_RAW_COLUMNS) + ", updated_at "
            "FROM ssp_raw WHERE date BETWEEN ? AND ? ORDER BY row_order ASC",
            (start, end),
        )
        return self._hydrate_ssp_raw_rows(cur.fetchall())

    def count_ssp_raw_rows_for_period_in_tx(self, conn: sqlite3.Connection, *, start_day: str, end_day: str) -> int:
        self._ensure_ssp_raw_table(conn)
        start = str(start_day or "").strip()
        end = str(end_day or "").strip()
        if not start or not end:
            row = conn.execute("SELECT COUNT(1) FROM ssp_raw").fetchone()
        else:
            row = conn.execute("SELECT COUNT(1) FROM ssp_raw WHERE date BETWEEN ? AND ?", (start, end)).fetchone()
        return int((row or [0])[0] or 0)

    def count_ssp_performance_facts_for_period_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        dataset: str,
        padding_scope: str,
        start_day: str,
        end_day: str,
    ) -> int:
        self._ensure_ssp_performance_tables(conn)
        row = conn.execute(
            """
            SELECT COUNT(1)
            FROM ssp_performance_facts
            WHERE dataset = ? AND padding_scope = ? AND date BETWEEN ? AND ?
            """,
            (str(dataset or ""), str(padding_scope or ""), str(start_day or ""), str(end_day or "")),
        ).fetchone()
        return int((row or [0])[0] or 0)

    def resolve_latest_ssp_raw_day_in_tx(self, conn: sqlite3.Connection) -> str:
        self._ensure_ssp_raw_table(conn)
        latest = conn.execute("SELECT MAX(date) FROM ssp_raw WHERE date != ''").fetchone()
        return str((latest or [""])[0] or "")

    def read_compact_ssp_anomaly_pair_for_period_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        start_day: str,
        end_day: str,
    ) -> tuple[list[dict], list[dict]]:
        self._ensure_ssp_raw_table(conn)
        self._ensure_ssp_performance_tables(conn)
        rows = conn.execute(
            """
            WITH raw_group AS (
              SELECT
                date,
                COALESCE(NULLIF(TRIM(supplier_name), ''), '未分類供應商') AS supplier_key,
                COALESCE(NULLIF(TRIM(site_name), ''), NULLIF(TRIM(placement_name), ''), '未命名網站') AS site_key,
                MIN(source) AS source,
                MIN(placement_id) AS placement_id,
                MIN(order_id) AS order_id,
                MIN(order_name) AS order_name,
                MIN(supplier_id) AS supplier_id,
                MIN(site_id) AS site_id,
                MAX(updated_at) AS updated_at,
                SUM(request) AS request,
                SUM(impression) AS impression,
                SUM(clicks) AS clicks,
                SUM(revenue) AS revenue,
                SUM(dsp_amount) AS dsp_amount
              FROM ssp_raw
              WHERE date BETWEEN ? AND ?
              GROUP BY date, supplier_key, site_key
            ),
            fact_group AS (
              SELECT
                date,
                COALESCE(NULLIF(TRIM(supplier_name), ''), '未分類供應商') AS supplier_key,
                COALESCE(NULLIF(TRIM(site_name), ''), NULLIF(TRIM(placement_name), ''), '未命名網站') AS site_key,
                SUM(impression) AS impression,
                SUM(clicks) AS clicks,
                SUM(revenue) AS revenue,
                SUM(dsp_amount) AS dsp_amount,
                SUM(active_view) AS active_view,
                SUM(invalid_click) AS invalid_click,
                SUM(invalid_impress) AS invalid_impress,
                SUM(profit) AS profit,
                SUM(site_mu) AS site_mu,
                SUM(advertiser_mu) AS advertiser_mu
              FROM ssp_performance_facts
              WHERE dataset = 'placement_hourly'
                AND padding_scope = 'excluding_padding'
                AND date BETWEEN ? AND ?
              GROUP BY date, supplier_key, site_key
            )
            SELECT
              raw_group.source, raw_group.date, raw_group.supplier_key, raw_group.site_key,
              raw_group.placement_id, raw_group.order_id, raw_group.order_name,
              raw_group.supplier_id, raw_group.site_id, raw_group.updated_at,
              raw_group.request,
              raw_group.impression, raw_group.clicks, raw_group.revenue, raw_group.dsp_amount,
              COALESCE(fact_group.impression, 0.0),
              COALESCE(fact_group.clicks, 0.0),
              COALESCE(fact_group.revenue, 0.0),
              COALESCE(fact_group.dsp_amount, 0.0),
              COALESCE(fact_group.active_view, 0.0),
              COALESCE(fact_group.invalid_click, 0.0),
              COALESCE(fact_group.invalid_impress, 0.0),
              COALESCE(fact_group.profit, 0.0),
              COALESCE(fact_group.site_mu, 0.0),
              COALESCE(fact_group.advertiser_mu, 0.0)
            FROM raw_group
            LEFT JOIN fact_group
              ON fact_group.date = raw_group.date
             AND fact_group.supplier_key = raw_group.supplier_key
             AND fact_group.site_key = raw_group.site_key
            ORDER BY raw_group.date ASC, raw_group.supplier_key ASC, raw_group.site_key ASC
            """,
            (str(start_day or ""), str(end_day or ""), str(start_day or ""), str(end_day or "")),
        ).fetchall()
        including_rows = self._hydrate_compact_ssp_anomaly_rows([raw[:15] for raw in rows])
        excluding_rows = self._hydrate_compact_ssp_anomaly_rows(
            [(*raw[:11], *raw[15:]) for raw in rows],
            padding_scope="mixed_request_including_metrics_excluding",
            pb=1,
            request_padding_scope="including_padding",
            metric_padding_scope="excluding_padding",
        )
        return including_rows, excluding_rows

    def read_compact_ssp_anomaly_rows_for_period_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        start_day: str,
        end_day: str,
    ) -> list[dict]:
        self._ensure_ssp_raw_table(conn)
        rows = conn.execute(
            """
            WITH normalized AS (
              SELECT
                date,
                COALESCE(NULLIF(TRIM(supplier_name), ''), '未分類供應商') AS supplier_key,
                COALESCE(NULLIF(TRIM(site_name), ''), NULLIF(TRIM(placement_name), ''), '未命名網站') AS site_key,
                MIN(source) AS source,
                MIN(placement_id) AS placement_id,
                MIN(order_id) AS order_id,
                MIN(order_name) AS order_name,
                MIN(supplier_id) AS supplier_id,
                MIN(site_id) AS site_id,
                MAX(updated_at) AS updated_at,
                SUM(request) AS request,
                SUM(impression) AS impression,
                SUM(clicks) AS clicks,
                SUM(revenue) AS revenue,
                SUM(dsp_amount) AS dsp_amount
              FROM ssp_raw
              WHERE date BETWEEN ? AND ?
              GROUP BY date, supplier_key, site_key
            )
            SELECT
              source, date, supplier_key, site_key, placement_id, order_id, order_name,
              supplier_id, site_id, updated_at, request, impression, clicks, revenue, dsp_amount
            FROM normalized
            ORDER BY date ASC, supplier_key ASC, site_key ASC
            """,
            (str(start_day or ""), str(end_day or "")),
        ).fetchall()
        return self._hydrate_compact_ssp_anomaly_rows(rows)

    def read_compact_ssp_anomaly_excluding_rows_for_period_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        start_day: str,
        end_day: str,
    ) -> list[dict]:
        self._ensure_ssp_raw_table(conn)
        self._ensure_ssp_performance_tables(conn)
        rows = conn.execute(
            """
            WITH raw_group AS (
              SELECT
                date,
                COALESCE(NULLIF(TRIM(supplier_name), ''), '未分類供應商') AS supplier_key,
                COALESCE(NULLIF(TRIM(site_name), ''), NULLIF(TRIM(placement_name), ''), '未命名網站') AS site_key,
                MIN(source) AS source,
                MIN(placement_id) AS placement_id,
                MIN(order_id) AS order_id,
                MIN(order_name) AS order_name,
                MIN(supplier_id) AS supplier_id,
                MIN(site_id) AS site_id,
                MAX(updated_at) AS updated_at,
                SUM(request) AS request
              FROM ssp_raw
              WHERE date BETWEEN ? AND ?
              GROUP BY date, supplier_key, site_key
            ),
            fact_group AS (
              SELECT
                date,
                COALESCE(NULLIF(TRIM(supplier_name), ''), '未分類供應商') AS supplier_key,
                COALESCE(NULLIF(TRIM(site_name), ''), NULLIF(TRIM(placement_name), ''), '未命名網站') AS site_key,
                SUM(impression) AS impression,
                SUM(clicks) AS clicks,
                SUM(revenue) AS revenue,
                SUM(dsp_amount) AS dsp_amount,
                SUM(active_view) AS active_view,
                SUM(invalid_click) AS invalid_click,
                SUM(invalid_impress) AS invalid_impress,
                SUM(profit) AS profit,
                SUM(site_mu) AS site_mu,
                SUM(advertiser_mu) AS advertiser_mu
              FROM ssp_performance_facts
              WHERE dataset = 'placement_hourly'
                AND padding_scope = 'excluding_padding'
                AND date BETWEEN ? AND ?
              GROUP BY date, supplier_key, site_key
            )
            SELECT
              raw_group.source, raw_group.date, raw_group.supplier_key, raw_group.site_key,
              raw_group.placement_id, raw_group.order_id, raw_group.order_name,
              raw_group.supplier_id, raw_group.site_id, raw_group.updated_at,
              raw_group.request,
              COALESCE(fact_group.impression, 0.0) AS impression,
              COALESCE(fact_group.clicks, 0.0) AS clicks,
              COALESCE(fact_group.revenue, 0.0) AS revenue,
              COALESCE(fact_group.dsp_amount, 0.0) AS dsp_amount,
              COALESCE(fact_group.active_view, 0.0) AS active_view,
              COALESCE(fact_group.invalid_click, 0.0) AS invalid_click,
              COALESCE(fact_group.invalid_impress, 0.0) AS invalid_impress,
              COALESCE(fact_group.profit, 0.0) AS profit,
              COALESCE(fact_group.site_mu, 0.0) AS site_mu,
              COALESCE(fact_group.advertiser_mu, 0.0) AS advertiser_mu
            FROM raw_group
            LEFT JOIN fact_group
              ON fact_group.date = raw_group.date
             AND fact_group.supplier_key = raw_group.supplier_key
             AND fact_group.site_key = raw_group.site_key
            ORDER BY raw_group.date ASC, raw_group.supplier_key ASC, raw_group.site_key ASC
            """,
            (str(start_day or ""), str(end_day or ""), str(start_day or ""), str(end_day or "")),
        ).fetchall()
        return self._hydrate_compact_ssp_anomaly_rows(
            rows,
            padding_scope="mixed_request_including_metrics_excluding",
            pb=1,
            request_padding_scope="including_padding",
            metric_padding_scope="excluding_padding",
        )

    def _hydrate_compact_ssp_anomaly_rows(
        self,
        raw_rows: list[tuple],
        *,
        padding_scope: str = "",
        pb: int | None = None,
        request_padding_scope: str = "",
        metric_padding_scope: str = "",
    ) -> list[dict]:
        out: list[dict] = []
        for idx, raw in enumerate(raw_rows):
            item = {
                "row_order": idx,
                "source": raw[0],
                "ts": f"{raw[1]} 00:00:00" if raw[1] else "",
                "date": raw[1],
                "hour": 0,
                "supplier_name": raw[2],
                "site_name": raw[3],
                "placement_name": raw[3],
                "placement_id": int(raw[4] or 0),
                "order_id": raw[5],
                "order_name": raw[6],
                "supplier_id": int(raw[7] or 0),
                "site_id": int(raw[8] or 0),
                "updated_at": raw[9],
                "request": float(raw[10] or 0.0),
                "impression": float(raw[11] or 0.0),
                "clicks": float(raw[12] or 0.0),
                "revenue": float(raw[13] or 0.0),
                "dsp_amount": float(raw[14] or 0.0),
                "active_view": float(raw[15] or 0.0) if len(raw) > 15 else 0.0,
                "invalid_click": float(raw[16] or 0.0) if len(raw) > 16 else 0.0,
                "invalid_impress": float(raw[17] or 0.0) if len(raw) > 17 else 0.0,
                "profit": float(raw[18] or 0.0) if len(raw) > 18 else 0.0,
                "site_mu": float(raw[19] or 0.0) if len(raw) > 19 else 0.0,
                "advertiser_mu": float(raw[20] or 0.0) if len(raw) > 20 else 0.0,
            }
            if padding_scope:
                item["padding_scope"] = padding_scope
            if pb is not None:
                item["pb"] = pb
            if request_padding_scope:
                item["request_padding_scope"] = request_padding_scope
            if metric_padding_scope:
                item["metric_padding_scope"] = metric_padding_scope
            out.append(item)
        return out

    def read_latest_ssp_raw_day_rows_in_tx(self, conn: sqlite3.Connection) -> list[dict]:
        self._ensure_ssp_raw_table(conn)
        latest_day = self.resolve_latest_ssp_raw_day_in_tx(conn)
        if not latest_day:
            return []
        cur = conn.execute(
            "SELECT row_order, " + ", ".join(SSP_RAW_COLUMNS) + ", updated_at "
            "FROM ssp_raw WHERE date = ? ORDER BY row_order ASC",
            (latest_day,),
        )
        return self._hydrate_ssp_raw_rows(cur.fetchall())

    def _hydrate_ssp_raw_rows(self, raw_rows: list[tuple]) -> list[dict]:
        rows: list[dict] = []
        for raw in raw_rows:
            row: dict[str, object] = {"row_order": int(raw[0])}
            for idx, col in enumerate(SSP_RAW_COLUMNS, start=1):
                row[col] = raw[idx]
            row["updated_at"] = raw[len(SSP_RAW_COLUMNS) + 1]
            rows.append(row)
        return rows

    def read_canonical_rows_in_tx(self, conn: sqlite3.Connection, workflow: str) -> list[dict]:
        rows = self._read_canonical_snapshot(conn, workflow)
        if workflow == "dsp":
            return self._apply_dsp_order_attributions_in_tx(conn, rows)
        return rows

    def resolve_trace_binding(self, conn: sqlite3.Connection, workflow: str, template_version: str, rule_version: str) -> dict[str, str]:
        self._ensure_tables(conn)
        template_row = conn.execute(
            """
            SELECT template_id, mapping_version
            FROM template_registry
            WHERE workflow = ? AND template_version = ? AND is_active = 1
            """,
            (workflow, template_version),
        ).fetchone()
        if not template_row:
            raise LookupError(
                f"找不到啟用中的 template registry: workflow={workflow}, template_version={template_version}"
            )
        rule_row = conn.execute(
            "SELECT rule_hash FROM ruleset_versions WHERE rule_version = ?",
            (rule_version,),
        ).fetchone()
        if not rule_row:
            raise LookupError(f"找不到 ruleset version: rule_version={rule_version}")
        binding_row = conn.execute(
            """
            SELECT id
            FROM rule_bindings
            WHERE workflow = ? AND template_id = ? AND rule_version = ?
            """,
            (workflow, str(template_row[0]), rule_version),
        ).fetchone()
        if not binding_row:
            raise LookupError(
                f"找不到 rule binding: workflow={workflow}, template_version={template_version}, rule_version={rule_version}"
            )
        return {
            "template_id": str(template_row[0]),
            "mapping_version": str(template_row[1]),
            "rule_hash": str(rule_row[0]),
        }

    def insert_run_log(self, conn: sqlite3.Connection, run_type: str, workflow: str, status: str, trace: TraceMeta, detail: dict) -> str:
        run_id = f"run-{uuid.uuid4().hex}"
        detail_payload = {
            **detail,
            "template_id": trace.template_id,
            "mapping_version": trace.mapping_version,
            "rule_hash": trace.rule_hash,
        }
        conn.execute(
            """
            INSERT INTO run_log(
              run_id, run_type, workflow, status,
              source_db_hash, canonical_token, template_version, rule_version,
              artifact_checksum, detail_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                run_type,
                workflow,
                status,
                trace.source_db_hash,
                trace.canonical_token,
                trace.template_version,
                trace.rule_version,
                trace.artifact_checksum,
                json.dumps(detail_payload, ensure_ascii=False),
                _now(),
            ),
        )
        return run_id

    def _fetch_latest_run_log(
        self,
        conn: sqlite3.Connection,
        *,
        workflow: str,
        run_types: tuple[str, ...],
    ) -> dict[str, object] | None:
        placeholders = ", ".join("?" for _ in run_types)
        cur = conn.execute(
            f"""
            SELECT
              run_id,
              run_type,
              created_at,
              rowid AS row_id,
              source_db_hash,
              canonical_token,
              template_version,
              rule_version,
              artifact_checksum,
              detail_json
            FROM run_log
            WHERE workflow = ? AND run_type IN ({placeholders})
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (workflow, *run_types),
        )
        row = cur.fetchone()
        if not row:
            return None
        detail: dict[str, object] = {}
        raw_detail = row[9]
        if isinstance(raw_detail, str) and raw_detail.strip():
            try:
                parsed = json.loads(raw_detail)
                if isinstance(parsed, dict):
                    detail = parsed
            except Exception:
                detail = {}
        return {
            "run_id": str(row[0]),
            "run_type": str(row[1]),
            "created_at": str(row[2]),
            "row_id": int(row[3]),
            "source_db_hash": str(row[4] or ""),
            "canonical_token": str(row[5] or ""),
            "template_version": str(row[6] or ""),
            "rule_version": str(row[7] or ""),
            "artifact_checksum": str(row[8] or ""),
            "detail": detail,
        }

    def get_tab4_delivery_state(self, conn: sqlite3.Connection, workflow: str) -> dict[str, object]:
        latest_delivery = self._fetch_latest_run_log(
            conn,
            workflow=workflow,
            run_types=("tab4_delivery",),
        )
        latest_change = self._fetch_latest_run_log(
            conn,
            workflow=workflow,
            run_types=("save", "modify"),
        )
        if latest_delivery is None:
            return {
                "ready": False,
                "reason": "pending_delivery",
                "updated_at": "",
                "last_delivery_run_id": "",
                "last_change_run_id": str((latest_change or {}).get("run_id", "")),
                "delivery_snapshot_token": "",
                "delivery_row_count": 0,
                "delivery_source_db_hash": "",
                "delivery_template_version": "",
                "delivery_rule_version": "",
                "delivery_week_start": "",
                "delivery_week_end": "",
            }
        delivery_detail = latest_delivery.get("detail")
        delivery_row_count = 0
        delivery_week_start = ""
        delivery_week_end = ""
        if isinstance(delivery_detail, dict):
            raw_row_count = delivery_detail.get("row_count")
            if isinstance(raw_row_count, (int, float)):
                delivery_row_count = int(raw_row_count)
            else:
                try:
                    delivery_row_count = int(str(raw_row_count or "0"))
                except Exception:
                    delivery_row_count = 0
            delivery_week_start = str(delivery_detail.get("week_start") or "")
            delivery_week_end = str(delivery_detail.get("week_end") or "")
        delivery_key = (
            str(latest_delivery["created_at"]),
            int(latest_delivery["row_id"]),
        )
        change_key = None
        if latest_change is not None:
            change_key = (
                str(latest_change["created_at"]),
                int(latest_change["row_id"]),
            )
        if change_key is not None and change_key > delivery_key:
            return {
                "ready": False,
                "reason": "rawdata_saved",
                "updated_at": str(latest_change["created_at"]),
                "last_delivery_run_id": str(latest_delivery["run_id"]),
                "last_change_run_id": str(latest_change["run_id"]),
                "delivery_snapshot_token": str(latest_delivery.get("canonical_token") or ""),
                "delivery_row_count": delivery_row_count,
                "delivery_source_db_hash": str(latest_delivery.get("source_db_hash") or ""),
                "delivery_template_version": str(latest_delivery.get("template_version") or ""),
                "delivery_rule_version": str(latest_delivery.get("rule_version") or ""),
                "delivery_week_start": delivery_week_start,
                "delivery_week_end": delivery_week_end,
            }
        delivery_snapshot_token = str(latest_delivery.get("canonical_token") or "")
        if not delivery_snapshot_token:
            return {
                "ready": False,
                "reason": "missing_snapshot_token",
                "updated_at": str(latest_delivery["created_at"]),
                "last_delivery_run_id": str(latest_delivery["run_id"]),
                "last_change_run_id": str((latest_change or {}).get("run_id", "")),
                "delivery_snapshot_token": "",
                "delivery_row_count": delivery_row_count,
                "delivery_source_db_hash": str(latest_delivery.get("source_db_hash") or ""),
                "delivery_template_version": str(latest_delivery.get("template_version") or ""),
                "delivery_rule_version": str(latest_delivery.get("rule_version") or ""),
                "delivery_week_start": delivery_week_start,
                "delivery_week_end": delivery_week_end,
            }
        return {
            "ready": True,
            "reason": "pivot_handoff",
            "updated_at": str(latest_delivery["created_at"]),
            "last_delivery_run_id": str(latest_delivery["run_id"]),
            "last_change_run_id": str((latest_change or {}).get("run_id", "")),
            "delivery_snapshot_token": delivery_snapshot_token,
            "delivery_row_count": delivery_row_count,
            "delivery_source_db_hash": str(latest_delivery.get("source_db_hash") or ""),
            "delivery_template_version": str(latest_delivery.get("template_version") or ""),
            "delivery_rule_version": str(latest_delivery.get("rule_version") or ""),
            "delivery_week_start": delivery_week_start,
            "delivery_week_end": delivery_week_end,
        }

    def assert_tab4_delivery_ready(self, conn: sqlite3.Connection, workflow: str) -> dict[str, object]:
        state = self.get_tab4_delivery_state(conn, workflow)
        if not bool(state.get("ready")):
            reason = str(state.get("reason") or "pending_delivery")
            raise PermissionError(f"tab4 delivery required: {reason}")
        snapshot_token = str(state.get("delivery_snapshot_token") or "")
        if not snapshot_token:
            raise PermissionError("tab4 delivery required: missing_snapshot_token")
        return state

    def insert_publish_run(
        self,
        conn: sqlite3.Connection,
        run_id: str,
        workflow: str,
        artifact_path: Path,
        trace: TraceMeta,
        status: str,
        week_start: str,
        week_end: str,
    ) -> None:
        detail_payload = {
            "workflow": workflow,
            "template_id": trace.template_id,
            "mapping_version": trace.mapping_version,
            "rule_hash": trace.rule_hash,
            "week_start": week_start,
            "week_end": week_end,
        }
        conn.execute(
            """
            INSERT INTO publish_runs(
              run_id, week_start, week_end, source_db_path, template_id,
              template_version, output_path, artifact_checksum, status,
              error_message, detail_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
            """,
            (
                run_id,
                week_start,
                week_end,
                str(self.db_path),
                trace.template_id,
                trace.template_version,
                str(artifact_path),
                trace.artifact_checksum,
                status,
                json.dumps(detail_payload, ensure_ascii=False),
                _now(),
            ),
        )

    def insert_evidence(self, conn: sqlite3.Connection, run_id: str, path: Path, checksum: str, status: str) -> None:
        conn.execute(
            """
            INSERT INTO evidence_index(run_id, scope, path, checksum, status, created_at)
            VALUES (?, 'export', ?, ?, ?, ?)
            """,
            (run_id, str(path), checksum, status, _now()),
        )

    def append_audit_event(
        self,
        conn: sqlite3.Connection,
        *,
        event_type: str,
        scope: str,
        status: str,
        payload: dict,
        strict: bool = False,
    ) -> bool:
        try:
            conn.execute(
                """
                INSERT INTO audit_log(event_type, scope, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    scope,
                    status,
                    json.dumps(payload, ensure_ascii=False),
                    _now(),
                ),
            )
            return True
        except Exception:
            if strict:
                raise
            return False

    def build_trace_meta(self, conn: sqlite3.Connection, workflow: str, template_version: str, rule_version: str, artifact_checksum: str = "") -> TraceMeta:
        binding = self.resolve_trace_binding(conn, workflow, template_version, rule_version)
        canonical_token = self.canonical_token(conn, workflow)
        return TraceMeta(
            source_db_hash=self._hash_payload({"workflow": workflow, "canonical_token": canonical_token}),
            canonical_token=canonical_token,
            template_version=template_version,
            rule_version=rule_version,
            artifact_checksum=artifact_checksum,
            template_id=binding["template_id"],
            mapping_version=binding["mapping_version"],
            rule_hash=binding["rule_hash"],
        )
