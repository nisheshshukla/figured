// Port of tests/test_isolation.py: monitors share nothing and per-run caches stay bounded.
// The thread-pool test has no counterpart: a RunMonitor is single-threaded in JS.
import { test } from "node:test";
import assert from "node:assert/strict";
import { RunMonitor } from "../src/agents/index.ts";
import { SourceStore } from "../src/agents/store.ts";
import { Policy } from "../src/policy.ts";

test("monitors do not leak into each other", () => {
  const a = new RunMonitor();
  const b = new RunMonitor();
  a.user("order ORD-1111111");
  assert.equal(b.beforeCall("get", { order_id: "ORD-1111111" }).action, "warn");
  assert.equal(a.beforeCall("get", { order_id: "ORD-1111111" }).action, "allow");
});

test("lookup memo is bounded", () => {
  const s = new SourceStore(new Policy(), null);
  s.add("user", "user", 1, "nothing");
  for (let i = 0; i < 20_050; i++) s.find("identifier", `ID-${String(i).padStart(7, "0")}`);
  // the memo is private; read it the way the Python test reads s._memo
  assert.ok((s as any).memo.size <= 20_001);
});

test("report is cumulative and decision is per call", () => {
  const m = new RunMonitor();
  m.user("order ORD-1111111");
  const first = m.beforeCall("get", { order_id: "ORD-1111111" });
  const second = m.beforeCall("get", { order_id: "ORD-9999999" });
  assert.ok(first.checks.length === 1 && second.checks.length === 1);
  assert.ok(m.report().checks.length === 2 && m.report().toolCalls === 2);
});
