import assert from "node:assert/strict";
import test from "node:test";

import { matchesDoohCategory } from "../src/components/workspaces/tab4CategoryRules.ts";

test("DOOH 類型由分類層級 D 判斷，不覆寫經銷商身分", () => {
  const row = {
    最終經銷商: "[台灣]域動行銷股份有限公司",
    分類層級B: "內部經銷商",
    分類層級D: "DOOH外部",
  };

  assert.equal(matchesDoohCategory(row, "DOOH外部"), true);
  assert.equal(matchesDoohCategory(row, "DOOH北流"), false);
});

test("DOOH 類型仍支援尚未重算的舊資料", () => {
  assert.equal(matchesDoohCategory({ 最終經銷商: "DOOH外部" }, "DOOH外部"), true);
});

test("經銷商層級不會蓋過 DOOH 類型", () => {
  const row = {
    最終經銷商: "外部經銷商",
    分類層級B: "外部經銷商",
    分類層級D: "DOOH北流",
  };

  assert.equal(matchesDoohCategory(row, "DOOH外部"), false);
  assert.equal(matchesDoohCategory(row, "DOOH北流"), true);
});
