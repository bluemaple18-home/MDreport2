import assert from "node:assert/strict";
import test from "node:test";
import {
  buildDemandScopeGroups,
  buildSspMediaDemandNotices,
  showDemandComplianceColumn,
} from "../src/components/workspaces/sspMediaDemandRules.ts";

test("traffic mode exposes traffic metrics and compliance only for the active scope", () => {
  const groups = buildDemandScopeGroups("all", "traffic");

  assert.deepEqual(groups.map((group) => group.label), ["全時段"]);
  assert.deepEqual(groups.flatMap((group) => group.metrics.map((metric) => metric.key)), ["request", "impression", "fr"]);
  assert.equal(showDemandComplianceColumn("traffic"), true);
});

test("performance mode exposes only CPC CPM CTR without compliance", () => {
  const groups = buildDemandScopeGroups("07-22", "performance");

  assert.deepEqual(groups.map((group) => group.label), ["0700-2200"]);
  assert.deepEqual(groups.flatMap((group) => group.metrics.map((metric) => metric.key)), ["cpc", "ecpm", "ctr"]);
  assert.equal(showDemandComplianceColumn("performance"), false);
});

test("media demand notices flag latest day performance risk", () => {
  const notices = buildSspMediaDemandNotices({
    dateKeys: ["2026-07-01", "2026-06-30"],
    scope: "all",
    rows: [
      {
        slot: {
          category: "蓋板",
          slot_order: 0,
          placement_id: "17207",
          placement_name: "MW_320x480_蓋版",
          media_target: 200,
          is_active: true,
        },
        latest_request: 190,
        latest_compliance_rate: 95,
        has_latest_date_data: true,
        metrics_by_date: {
          "2026-07-01": {
            all: { complianceRate: 95, request: 190, impression: 100, clicks: 4, revenue: 8, dspAmount: 0, fr: 52.6, ctr: 4, ecpm: 80, cpc: 2 },
            "07-22": { complianceRate: 0, request: 0, impression: 0, clicks: 0, revenue: 0, dspAmount: 0, fr: 0, ctr: 0, ecpm: 0, cpc: 0 },
          },
          "2026-06-30": {
            all: { complianceRate: 110, request: 220, impression: 120, clicks: 12, revenue: 12, dspAmount: 0, fr: 54.5, ctr: 10, ecpm: 100, cpc: 1 },
            "07-22": { complianceRate: 0, request: 0, impression: 0, clicks: 0, revenue: 0, dspAmount: 0, fr: 0, ctr: 0, ecpm: 0, cpc: 0 },
          },
        },
      },
      {
        slot: {
          category: "蓋板",
          slot_order: 1,
          placement_id: "17927",
          placement_name: "MW_置底創意",
          media_target: 100,
          is_active: true,
        },
        latest_request: 300,
        latest_compliance_rate: 300,
        has_latest_date_data: true,
        metrics_by_date: {
          "2026-07-01": {
            all: { complianceRate: 300, request: 300, impression: 180, clicks: 18, revenue: 18, dspAmount: 0, fr: 60, ctr: 10, ecpm: 100, cpc: 1 },
            "07-22": { complianceRate: 0, request: 0, impression: 0, clicks: 0, revenue: 0, dspAmount: 0, fr: 0, ctr: 0, ecpm: 0, cpc: 0 },
          },
          "2026-06-30": {
            all: { complianceRate: 280, request: 280, impression: 160, clicks: 16, revenue: 16, dspAmount: 0, fr: 57.1, ctr: 10, ecpm: 100, cpc: 1 },
            "07-22": { complianceRate: 0, request: 0, impression: 0, clicks: 0, revenue: 0, dspAmount: 0, fr: 0, ctr: 0, ecpm: 0, cpc: 0 },
          },
        },
      },
    ],
  });

  assert.equal(notices.length, 1);
  assert.equal(notices[0].placementId, "17207");
  assert.deepEqual(notices[0].reasons.map((reason) => reason.key), ["cpc", "ctr"]);
});

test("media demand notices respect custom performance threshold", () => {
  const rows = [
    {
      slot: {
        category: "蓋板",
        slot_order: 0,
        placement_id: "17207",
        placement_name: "MW_320x480_蓋版",
        media_target: 200,
        is_active: true,
      },
      latest_request: 190,
      latest_compliance_rate: 95,
      has_latest_date_data: true,
      metrics_by_date: {
        "2026-07-01": {
          all: { complianceRate: 95, request: 190, impression: 100, clicks: 4, revenue: 8, dspAmount: 0, fr: 52.6, ctr: 4, ecpm: 80, cpc: 2 },
          "07-22": { complianceRate: 0, request: 0, impression: 0, clicks: 0, revenue: 0, dspAmount: 0, fr: 0, ctr: 0, ecpm: 0, cpc: 0 },
        },
        "2026-06-30": {
          all: { complianceRate: 110, request: 220, impression: 120, clicks: 12, revenue: 12, dspAmount: 0, fr: 54.5, ctr: 10, ecpm: 100, cpc: 1 },
          "07-22": { complianceRate: 0, request: 0, impression: 0, clicks: 0, revenue: 0, dspAmount: 0, fr: 0, ctr: 0, ecpm: 0, cpc: 0 },
        },
      },
    },
  ];

  const sensitive = buildSspMediaDemandNotices({
    dateKeys: ["2026-07-01", "2026-06-30"],
    scope: "all",
    performanceThresholdPercent: 20,
    rows,
  });
  const strict = buildSspMediaDemandNotices({
    dateKeys: ["2026-07-01", "2026-06-30"],
    scope: "all",
    performanceThresholdPercent: 120,
    rows,
  });

  assert.equal(sensitive.length, 1);
  assert.equal(strict.length, 0);
});
