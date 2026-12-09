// The shared OpenTelemetry vectors (tests/vectors/otel.json, written by
// benchmarks/otel_roundtrip.py --write-vectors): the messages read from each OTLP/JSON export, the report
// and its events must equal Python's.
import { test } from "node:test";
import assert from "node:assert/strict";
import { ground, trace } from "../src/index.ts";
import { EVALUATION, RunMonitor, checkRun, isOtlp, messagesFromOtlp } from "../src/agents/index.ts";
import { evaluateCase } from "../src/evals.ts";
import { VECTORS, diff, readJson } from "./helpers.ts";

interface Vector {
  id: string;
  otlp: unknown;
  messages: unknown;
  report: unknown;
  events: unknown;
}

const CASES = readJson<Vector[]>(VECTORS + "otel.json");

for (const v of CASES) {
  test(`otel vector ${v.id}`, () => {
    assert.ok(isOtlp(v.otlp));
    assert.deepEqual(diff(messagesFromOtlp(v.otlp), v.messages), []);
    const report = checkRun(v.otlp as unknown[]);
    assert.deepEqual(diff(report.toDict(), v.report), []);
    assert.deepEqual(diff(report.toOtelEvents(), v.events), []);
  });
}

test("otel: events follow the conventions", () => {
  const m = new RunMonitor();
  m.user("Refund order ORD-88213.");
  const d = m.beforeCall("refund", { order_id: "ORD-88231" });
  const events = [
    ...trace("Revenue was $4.82M.", [{ q: "Q3", revenue: 4820000 }]).toOtelEvents(),
    ...ground("ORD-88231 is refunded.", [{ id: "ORD-88213" }]).toOtelEvents(),
    ...m.report().toOtelEvents(),
    d.toOtelEvent("refund", "call_1"),
  ];
  for (const e of events) {
    assert.equal(e.name, EVALUATION);
    for (const k of ["gen_ai.evaluation.name", "gen_ai.evaluation.score.value", "gen_ai.evaluation.score.label", "gen_ai.evaluation.explanation"]) {
      assert.ok(k in e.attributes, k);
    }
    const score = e.attributes["gen_ai.evaluation.score.value"] as number;
    assert.ok(score >= 0 && score <= 1);
  }
  assert.deepEqual(
    events.map((e) => e.attributes["gen_ai.evaluation.score.label"]),
    ["ok", "unsourced", "warn", "warn"],
  );
  assert.equal(events[0]!.attributes["figured.chance"], 0);
  assert.equal(events[3]!.attributes["gen_ai.tool.call.id"], "call_1");
  assert.match(String(events[3]!.attributes["gen_ai.evaluation.explanation"]), /ORD-88231/);
});

test("otel: an eval case may be an OTLP export", () => {
  const bad = CASES.find((v) => v.id === "hand/tool-spans-only")!;
  assert.equal(evaluateCase(JSON.parse(JSON.stringify(bad.otlp))).status, "block");
});

test("otel: not OTLP", () => {
  assert.ok(!isOtlp([{ role: "user", content: "hi" }]));
  assert.ok(!isOtlp({ resourceSpans: "x" }));
  assert.deepEqual(messagesFromOtlp({ resourceSpans: [] }), []);
  const junk = { resourceSpans: [null, { scopeSpans: [{ spans: [null, { attributes: [{ no: 1 }] }] }] }] };
  assert.deepEqual(messagesFromOtlp(junk), []);
});
