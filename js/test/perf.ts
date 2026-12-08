/**
 * Latency guards, the same shape as the Python suite's tests/test_perf.py. Absolute budgets are loose
 * so slow CI machines pass; the ratio is the real guard: a lookup must not get slower as the session
 * grows. `npm run perf` prints the numbers; `node --test test/perf.ts` asserts them.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { trace } from "../src/index.ts";
import { RunMonitor } from "../src/agents/index.ts";
import { Random } from "../src/py.ts";

function session(nResults: number, size = 2_000): [RunMonitor, string[]] {
  const rng = new Random(1);
  const m = new RunMonitor();
  m.user("My user id is u_123456 and I want to refund order ORD-1000042.");
  const ids: string[] = [];
  for (let i = 0; i < nResults; i++) {
    const items: object[] = [];
    while (JSON.stringify(items).length < size) {
      const oid = `ORD-${Math.floor(rng.uniform(1_000_000, 9_999_999))}`;
      ids.push(oid);
      items.push({ id: oid, price: Math.round(rng.uniform(5, 900) * 100) / 100, date: `2026-10-0${1 + Math.floor(rng.uniform(0, 9))}` });
    }
    m.toolResult(`search_${i}`, { items });
  }
  return [m, ids];
}

function median(xs: number[]): number {
  const s = [...xs].sort((a, b) => a - b);
  return s.length % 2 ? s[(s.length - 1) / 2]! : (s[s.length / 2 - 1]! + s[s.length / 2]!) / 2;
}

function medianCallUs(m: RunMonitor, ids: string[], n = 300): number {
  const rng = new Random(2);
  const times: number[] = [];
  for (let k = 0; k < n; k++) {
    const args = { order_id: ids[Math.floor(rng.uniform(0, ids.length))]!, amount: Math.round(rng.uniform(5, 900) * 100) / 100, date: "2026-10-05" };
    const t = performance.now();
    m.beforeCall("refund", args);
    times.push((performance.now() - t) * 1000);
  }
  return median(times);
}

const ROWS = Array.from({ length: 12 }, (_, i) => ({ r: `row${i}`, revenue: 1000 + 37 * i, orders: 10 + i }));
const TEXT = "Revenue was 1,444 in one row and 13,700 overall, about 8.5% from the top row.";
function traceUs(): number {
  const times: number[] = [];
  for (let k = 0; k < 200; k++) {
    const t = performance.now();
    trace(TEXT, ROWS);
    times.push((performance.now() - t) * 1000);
  }
  return median(times);
}

test("lookup cost does not grow with the session", () => {
  const small = medianCallUs(...session(10));
  const large = medianCallUs(...session(200));
  console.log(`beforeCall median: 10 sources ${small.toFixed(0)} µs, 200 sources ${large.toFixed(0)} µs`);
  assert.ok(large < 4 * small + 50, `10 sources: ${small.toFixed(0)} µs, 200 sources: ${large.toFixed(0)} µs`);
  assert.ok(large < 2_000, `200 sources: ${large.toFixed(0)} µs median`);
});

test("beforeCall budget on a short session", () => {
  const us = medianCallUs(...session(5));
  console.log(`beforeCall median, 5 sources: ${us.toFixed(0)} µs`);
  assert.ok(us < 1_000);
});

test("trace budget", () => {
  const us = traceUs();
  console.log(`trace median: ${us.toFixed(0)} µs`);
  assert.ok(us < 5_000);
});

test("repeated values are memoized", () => {
  const [m, ids] = session(100);
  assert.ok(medianCallUs(m, ids.slice(0, 1), 50) < 1_000);
});
