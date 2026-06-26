import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { Script } from "node:vm";
import ts from "typescript";

function loadDeriveBusyState(): (
  currentBusyCount: number,
  nextBusy: boolean,
) => { busy: boolean; busyCount: number } {
  const sourcePath = join(process.cwd(), "src/state/useRuntimeStore.ts");
  const source = readFileSync(sourcePath, "utf8");
  const start = source.indexOf("export function deriveBusyState");
  const end = source.indexOf("function applyFramePayload", start);
  assert.ok(start >= 0, "deriveBusyState 函式不存在");
  assert.ok(end > start, "deriveBusyState 函式片段擷取失敗");
  const snippet = source.slice(start, end);
  const transpiled = ts.transpileModule(snippet, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
    },
  }).outputText;
  const runtime = { exports: {} as Record<string, unknown> };
  const script = new Script(transpiled);
  script.runInNewContext({
    exports: runtime.exports,
    module: runtime,
    Math,
  });
  const fn = runtime.exports.deriveBusyState;
  assert.equal(typeof fn, "function", "deriveBusyState 載入失敗");
  return fn as (
    currentBusyCount: number,
    nextBusy: boolean,
  ) => { busy: boolean; busyCount: number };
}

const deriveBusyState = loadDeriveBusyState();

function toPlain(value: unknown): unknown {
  return JSON.parse(JSON.stringify(value));
}

test("busy remains true until all concurrent runtime requests finish", () => {
  let state = deriveBusyState(0, true);
  assert.deepEqual(toPlain(state), { busy: true, busyCount: 1 });

  state = deriveBusyState(state.busyCount, true);
  assert.deepEqual(toPlain(state), { busy: true, busyCount: 2 });

  state = deriveBusyState(state.busyCount, false);
  assert.deepEqual(toPlain(state), { busy: true, busyCount: 1 });

  state = deriveBusyState(state.busyCount, false);
  assert.deepEqual(toPlain(state), { busy: false, busyCount: 0 });
});

test("busy counter never drops below zero", () => {
  assert.deepEqual(toPlain(deriveBusyState(0, false)), { busy: false, busyCount: 0 });
});
