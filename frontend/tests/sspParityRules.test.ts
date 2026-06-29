import assert from "node:assert/strict";
import test from "node:test";
import {
  filterSupplierSummaries,
  isAsciiDigitInput,
  isLatestDateAnomaly,
  isSupplierLevelAnomaly,
  meetsSupplierAnomalyListImpressionFloor,
  MIN_SUPPLIER_7D_IMPRESSIONS,
  normalizeAsciiDigitInput,
} from "../src/components/workspaces/sspParityRules.ts";

test("only latest-day supplier-level anomalies enter anomaly display mode", () => {
  const summaries = [
    { supplier: "A", anomalyDayCount: 0, anomalySiteCount: 3, latestDateAnomaly: false, latest7DayImpressions: 200000 },
    { supplier: "B", anomalyDayCount: 2, anomalySiteCount: 0, latestDateAnomaly: false, latest7DayImpressions: 200000 },
    { supplier: "C", anomalyDayCount: 0, anomalySiteCount: 0, latestDateAnomaly: false, latest7DayImpressions: 200000 },
    { supplier: "D", anomalyDayCount: 1, anomalySiteCount: 0, latestDateAnomaly: true, latest7DayImpressions: 200000 },
  ];

  const filtered = filterSupplierSummaries("anomaly", summaries);

  assert.deepEqual(
    filtered.map((item) => item.supplier),
    ["D"],
  );
});

test("anomaly list impression floor is separate from supplier-level anomaly", () => {
  const summaries = [
    {
      supplier: "Below",
      anomalyDayCount: 1,
      anomalySiteCount: 0,
      latestDateAnomaly: true,
      latest7DayImpressions: MIN_SUPPLIER_7D_IMPRESSIONS - 1,
    },
    {
      supplier: "AtFloor",
      anomalyDayCount: 1,
      anomalySiteCount: 0,
      latestDateAnomaly: true,
      latest7DayImpressions: MIN_SUPPLIER_7D_IMPRESSIONS,
    },
  ];

  assert.deepEqual(
    filterSupplierSummaries("anomaly", summaries).map((item) => item.supplier),
    ["Below", "AtFloor"],
  );
  assert.equal(meetsSupplierAnomalyListImpressionFloor(summaries[0]), false);
  assert.equal(meetsSupplierAnomalyListImpressionFloor(summaries[1]), true);
});

test("supplier row red state follows latest-day supplier-level DoD only", () => {
  assert.equal(isSupplierLevelAnomaly({ anomalyDayCount: 0, anomalySiteCount: 5, latestDateAnomaly: false, latest7DayImpressions: 200000 }), false);
  assert.equal(isSupplierLevelAnomaly({ anomalyDayCount: 1, anomalySiteCount: 0, latestDateAnomaly: false, latest7DayImpressions: 200000 }), false);
  assert.equal(isSupplierLevelAnomaly({ anomalyDayCount: 1, anomalySiteCount: 0, latestDateAnomaly: true, latest7DayImpressions: 200000 }), true);
});

test("latest date anomaly drives supplier row highlight", () => {
  assert.equal(isLatestDateAnomaly({ "2026-05-10": false, "2026-05-09": true }, "2026-05-10"), false);
  assert.equal(isLatestDateAnomaly({ "2026-05-10": true, "2026-05-09": false }, "2026-05-10"), true);
});

test("DoD threshold accepts ASCII digits only", () => {
  assert.equal(isAsciiDigitInput("500"), true);
  assert.equal(isAsciiDigitInput(""), true);
  assert.equal(isAsciiDigitInput("５００"), false);
  assert.equal(isAsciiDigitInput("50.5"), false);
  assert.equal(isAsciiDigitInput("-500"), false);
  assert.equal(isAsciiDigitInput("5e2"), false);
  assert.equal(normalizeAsciiDigitInput("5０a0.2"), "502");
  assert.equal(normalizeAsciiDigitInput("0300"), "300");
  assert.equal(normalizeAsciiDigitInput("000"), "0");
  assert.equal(normalizeAsciiDigitInput(""), "");
});
