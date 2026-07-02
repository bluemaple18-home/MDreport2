import type { SspMediaDemandViewRow } from "../../types";

export type DemandMetricKey = "request" | "impression" | "fr" | "ctr" | "ecpm" | "cpc" | "complianceRate";
export type DemandMetricMode = "traffic" | "performance";
export type DemandScope = "all" | "07-22";
export type DemandMetricSpec = {
  key: Exclude<DemandMetricKey, "complianceRate">;
  label: string;
};
export type DemandScopeGroup = {
  scope: DemandScope;
  label: string;
  metrics: DemandMetricSpec[];
};

export const DEMAND_METRIC_MODES: Array<{ key: DemandMetricMode; label: string }> = [
  { key: "traffic", label: "流量" },
  { key: "performance", label: "成效" },
];

const DEMAND_SCOPE_LABELS: Record<DemandScope, string> = {
  all: "全時段",
  "07-22": "0700-2200",
};

const DEMAND_METRICS_BY_MODE: Record<DemandMetricMode, DemandMetricSpec[]> = {
  traffic: [
    { key: "request", label: "請求" },
    { key: "impression", label: "曝光" },
    { key: "fr", label: "FR" },
  ],
  performance: [
    { key: "cpc", label: "CPC" },
    { key: "ecpm", label: "CPM" },
    { key: "ctr", label: "CTR" },
  ],
};

export function buildDemandScopeGroups(scope: DemandScope, mode: DemandMetricMode): DemandScopeGroup[] {
  return [
    {
      scope,
      label: DEMAND_SCOPE_LABELS[scope],
      metrics: DEMAND_METRICS_BY_MODE[mode],
    },
  ];
}

export function showDemandComplianceColumn(mode: DemandMetricMode): boolean {
  return mode === "traffic";
}

export type SspMediaDemandNoticeReason = {
  key: "cpc" | "ecpm" | "ctr";
  label: string;
  tone: "bad" | "good" | "neutral";
};

export type SspMediaDemandNotice = {
  placementId: string;
  placementName: string;
  latestRequest: number;
  latestDate: string;
  reasons: SspMediaDemandNoticeReason[];
};

function safeMetric(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function formatChangePercent(value: number): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${(value * 100).toFixed(1)}%`;
}

function metricChange(latest: number, previous: number): number {
  if (previous <= 0) {
    return 0;
  }
  return (latest - previous) / previous;
}

export function buildSspMediaDemandNotices({
  rows,
  dateKeys,
  scope,
  performanceThresholdPercent = 20,
  limit = 8,
}: {
  rows: SspMediaDemandViewRow[];
  dateKeys: string[];
  scope: DemandScope;
  performanceThresholdPercent?: number;
  limit?: number;
}): SspMediaDemandNotice[] {
  const latestDate = dateKeys[0] || "";
  const previousDate = dateKeys[1] || "";
  const performanceChangeThreshold = Math.max(0, performanceThresholdPercent) / 100;
  if (!latestDate) {
    return [];
  }

  const notices: SspMediaDemandNotice[] = [];
  for (const row of rows) {
    const latest = row.metrics_by_date?.[latestDate]?.[scope];
    if (!latest) {
      continue;
    }
    const previous = previousDate ? row.metrics_by_date?.[previousDate]?.[scope] : undefined;
    const reasons: SspMediaDemandNoticeReason[] = [];

    if (previous) {
      const cpcChange = metricChange(safeMetric(latest.cpc), safeMetric(previous.cpc));
      if (cpcChange >= performanceChangeThreshold) {
        reasons.push({ key: "cpc", label: `CPC DoD ${formatChangePercent(cpcChange)}`, tone: "bad" });
      }
      const cpmChange = metricChange(safeMetric(latest.ecpm), safeMetric(previous.ecpm));
      if (cpmChange >= performanceChangeThreshold) {
        reasons.push({ key: "ecpm", label: `CPM DoD ${formatChangePercent(cpmChange)}`, tone: "bad" });
      }
      const ctrChange = metricChange(safeMetric(latest.ctr), safeMetric(previous.ctr));
      if (ctrChange <= -performanceChangeThreshold) {
        reasons.push({ key: "ctr", label: `CTR DoD ${formatChangePercent(ctrChange)}`, tone: "bad" });
      }
    }

    if (reasons.length > 0) {
      notices.push({
        placementId: String(row.slot?.placement_id || ""),
        placementName: String(row.slot?.placement_name || ""),
        latestRequest: safeMetric(latest.request),
        latestDate,
        reasons,
      });
    }
  }

  return notices
    .sort((left, right) => right.latestRequest - left.latestRequest)
    .slice(0, Math.max(1, limit));
}
