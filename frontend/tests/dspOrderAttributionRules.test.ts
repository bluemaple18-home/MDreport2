import assert from "node:assert/strict";
import test from "node:test";
import {
  buildAttributionChanges,
  canPreviewAttribution,
  filterAttributionOrders,
  groupAttributionOrders,
  TARGET_EXCLUDED,
  TARGET_SYSTEM,
} from "../src/components/workspaces/dspOrderAttributionRules.ts";

test("orders are grouped by final attribution and preserve whole-order amounts", () => {
  const groups = groupAttributionOrders([
    { order_id: "A", system_distributor: "甲", final_distributor: "乙", status: "distributor", manually_adjusted: true, current_week_amount: 20, other_period_amount: 5, row_count: 2 },
    { order_id: "B", system_distributor: "甲", final_distributor: "乙", status: "system", manually_adjusted: false, current_week_amount: 30, other_period_amount: 0, row_count: 1 },
    { order_id: "C", system_distributor: "甲", final_distributor: "排除區", status: "excluded", manually_adjusted: true, current_week_amount: 10, other_period_amount: 0, row_count: 1 },
  ]);
  assert.equal(groups[0].distributor, "乙");
  assert.equal(groups[0].amount, 50);
  assert.equal(groups[0].orders.length, 2);
  assert.equal(groups[1].distributor, "排除區");
});

test("order search matches both name and number fragments", () => {
  const orders = [
    { order_id: "(41612)24122405 / 26012802_MF曝光_華南永昌", system_distributor: "甲", final_distributor: "甲", status: "system", manually_adjusted: false, current_week_amount: 20, other_period_amount: 5, row_count: 2 },
    { order_id: "(50001)品牌活動_夏季檔", system_distributor: "乙", final_distributor: "乙", status: "system", manually_adjusted: false, current_week_amount: 30, other_period_amount: 0, row_count: 1 },
  ];

  assert.deepEqual(filterAttributionOrders(orders, "26012802").map((order) => order.order_id), [orders[0].order_id]);
  assert.deepEqual(filterAttributionOrders(orders, "華南 永昌").map((order) => order.order_id), [orders[0].order_id]);
  assert.deepEqual(filterAttributionOrders(orders, "夏季檔").map((order) => order.order_id), [orders[1].order_id]);
  assert.equal(filterAttributionOrders(orders, "不存在").length, 0);
});

test("draft targets are explicit and amount is never part of a change", () => {
  assert.deepEqual(buildAttributionChanges(["A"], "乙"), [
    { order_id: "A", target_type: "distributor", target_distributor: "乙" },
  ]);
  assert.deepEqual(buildAttributionChanges(["A"], TARGET_EXCLUDED), [{ order_id: "A", target_type: "excluded" }]);
  assert.deepEqual(buildAttributionChanges(["A"], TARGET_SYSTEM), [{ order_id: "A", target_type: "system" }]);
});

test("other reason requires explanatory text before preview", () => {
  assert.equal(canPreviewAttribution(["A"], "乙", "distributor_misclassified", ""), true);
  assert.equal(canPreviewAttribution(["A"], "乙", "other", ""), false);
  assert.equal(canPreviewAttribution(["A"], "乙", "other", "補充說明"), true);
});
