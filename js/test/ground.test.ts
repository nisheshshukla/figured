// The shared ground vectors (tests/vectors/ground.json, written by python -m tests.export_ground): every
// report must equal Python's, field by field.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ground, GroundReport } from "../src/index.ts";
import { AgentPolicy, RunMonitor } from "../src/agents/index.ts";

interface Vector {
  id: string;
  answer: string;
  sources: unknown[];
  question?: string | string[];
  system?: string;
  history?: string[];
  labels?: string[];
  arithmetic?: "lenient" | "exact" | "off";
  percentages?: boolean;
  extractive?: boolean;
  rows?: boolean;
  near?: boolean;
  omissions?: boolean;
  consistency?: boolean;
  quotes?: boolean;
  markers?: boolean;
  report: unknown;
  cited: unknown;
  support: unknown;
}

const VECTORS = JSON.parse(readFileSync(new URL("../../tests/vectors/ground.json", import.meta.url), "utf8")) as Vector[];

for (const v of VECTORS) {
  test(`ground vector ${v.id}`, () => {
    const r = ground(v.answer, v.sources, { question: v.question, system: v.system, history: v.history, labels: v.labels, arithmetic: v.arithmetic, percentages: v.percentages, extractive: v.extractive, rows: v.rows, near: v.near, omissions: v.omissions, consistency: v.consistency, quotes: v.quotes, cited: v.markers });
    assert.deepEqual(r.toDict(), v.report);
    assert.deepEqual(JSON.parse(JSON.stringify(r)), v.report);
    const cited = v.markers ? { citations: r.citations(), annotated: r.annotated(), attribution: r.attribution() } : { citations: r.citations(), annotated: r.annotated() };
    assert.deepEqual(JSON.parse(JSON.stringify(cited)), v.cited);
    assert.deepEqual(JSON.parse(JSON.stringify({ sentences: r.support(), score: r.supportScore() })), v.support);
  });
}

test("ground: explain and source shapes", () => {
  const r = ground("Order ORD-88231 arrives March 15.", [{ order_id: "ORD-88213", eta: "2025-03-14" }]);
  assert.ok(r instanceof GroundReport);
  assert.deepEqual([r.ok, r.unsourced], [false, ["ORD-88231", "March 15"]]);
  assert.equal(r.explain().split("\n")[0], "UNSOURCED · 2 checked · 2 unsourced");
  const row = { id: "ORD-88213" };
  assert.ok(ground("ORD-88213", row).ok); // one object is one source
  assert.ok(ground("ORD-88213", "see ORD-88213").ok); // one passage
  assert.equal(ground("ORD-88213", new Map([["orders", row]])).toDict().values[0]!.source, "orders");
  assert.ok(ground("ORD-88213", null, { question: "ORD-88213" }).ok);
  assert.ok(!ground("ORD-88213").ok);
  assert.throws(() => ground("x", [row, row], { labels: ["a"] }), /1 labels for 2 sources/);
});

test("ground: the answer does not vouch for itself", () => {
  const r = ground("Pay $300 + $113 = $413. Again: $413.", [{ note: "no amounts here" }]);
  assert.deepEqual(r.unsourced, ["$300", "$113", "$413", "$413"]);
});

test("ground: times are checked in answers, not by default in agent messages", () => {
  const hours = { hours: { Tuesday: "16:30-21:0" } };
  assert.ok(ground("Open 4:30 PM to 9 PM.", [hours]).ok);
  assert.deepEqual(ground("Open 4:30 AM to 9 PM.", [hours]).unsourced, ["4:30 AM"]);
  assert.ok(ground("Open 4:30 AM.", [hours], { policy: new AgentPolicy() }).ok); // a policy of your own: no "time"
  const m = new RunMonitor();
  m.toolResult("hours", hours);
  assert.deepEqual(m.assistant("Open 4:30 AM."), []); // advice and conversions in an agent's messages
  const timed = new RunMonitor(new AgentPolicy({ kinds: [...new AgentPolicy().kinds, "time"] as never }));
  timed.toolResult("hours", hours);
  assert.deepEqual(timed.assistant("Open 4:30 AM.").map((c) => c.status), ["unsourced"]);
});

test("ground: quotes are checked word for word", () => {
  const src = ["The Court held: the contract is void ab initio. Notice must be given in writing, by mail."];
  const said = 'The court said "the contract is VOID" and "notice may be given by phone".';
  assert.equal(ground(said, src).checks.length, 0); // off by default
  const r = ground(said, src, { quotes: true });
  assert.deepEqual(r.checks.map((c) => [c.kind, c.status]), [["quote", "sourced"], ["quote", "unsourced"]]);
  assert.deepEqual(r.unsourced, ['"notice may be given by phone"']);
  assert.deepEqual(r.findings.map((f) => f.type), ["misquoted"]);
  assert.equal(r.citations()[0]!.quote!.start, src[0]!.indexOf("the contract"));
  const q = ground('You asked about "late fees in May".', src, { question: 'What about "late fees in May"?', quotes: true });
  assert.ok(q.ok);
  assert.equal(q.citations()[0]!.source, "question");
  for (const s of [src, ["x ".repeat(1500) + src[0]]]) {
    assert.ok(ground('It held "the contract ... void [ab] initio".', s, { quotes: true }).ok);
    assert.ok(!ground('It held "void ... the contract".', s, { quotes: true }).ok);
  }
});

test("ground: cited sentences are held by the sources they cite", () => {
  const src = ["The Eiffel Tower is 330 metres tall.", "The tower opened to the public in 1889."];
  const said = "The tower is 330 metres tall [2]. It opened to the public in 1889. [1]";
  assert.deepEqual(ground(said, src).toDict(), ground(said.replace(" [2]", "").replace(" [1]", ""), src).toDict()); // off by default
  assert.deepEqual(ground(said, src).attribution(), []);
  const r = ground(said, src, { cited: true });
  const rows = r.attribution();
  assert.deepEqual(rows.map((x) => [x.cites, x.verdict, x.instead]), [[["source2"], "misattributed", "source1"], [["source1"], "misattributed", "source2"]]);
  assert.deepEqual(rows[0]!.values, [{ value: "330", start: 13, end: 16, sources: ["source1"] }]);
  assert.ok(r.ok);
  assert.deepEqual(r.findings.map((f) => f.type), ["misattributed", "misattributed"]);
  const ok = ground("The tower is 330 metres tall [1]. It opened to the public in 1889 [Doc 2].", src, { cited: true });
  assert.deepEqual(ok.attribution().map((x) => x.verdict), ["supported", "supported"]);
  assert.deepEqual(ground("It opened in 1889 [3].", src, { cited: true }).findings.map((f) => f.type), ["dangling"]);
  const two = [src[0]!, "Critics: a gigantic black smokestack."];
  assert.deepEqual(ground('Critics called it "a gigantic black smokestack" [2].', two, { cited: true }).attribution().map((x) => x.verdict), ["supported"]);
  assert.deepEqual(ground('Critics called it "a gigantic black smokestack" [1].', two, { cited: true }).attribution().map((x) => [x.verdict, x.instead]), [["misattributed", "source2"]]);
});
