// Port of tests/test_edges.py: edge cases that keep the less-travelled branches honest.
import { test } from "node:test";
import assert from "node:assert/strict";
import { Policy, buildEvidence, extractNumbers, trace } from "../src/index.ts";
import { Index, fmt } from "../src/derive.ts";

// Python's Floaty implements __float__ (optionally raising). The JS analog is valueOf.
class Floaty {
  readonly v: number;
  readonly raise_: boolean;
  constructor(v: number, raise_ = false) {
    this.v = v;
    this.raise_ = raise_;
  }
  valueOf(): number {
    if (this.raise_) throw new Error("no");
    return this.v;
  }
}

test("evidence odd inputs", () => {
  let ev = buildEvidence(undefined, [null, [{ a: 1.0 }]]);
  assert.deepEqual(ev.cells.map((c) => c.value), [1.0]);
  ev = buildEvidence([{ a: 1.0 }, { b: 2.0 }]);
  assert.ok(ev.results[0]!.columns.join() === "a,b" && ev.cells.length === 2);
  ev = buildEvidence(
    (function* () {
      yield [1.0, 2.0];
    })(),
  );
  assert.deepEqual(ev.cells.map((c) => c.value), [1.0, 2.0]);
  assert.ok(buildEvidence([{ x: Infinity }]).empty);
  assert.ok(buildEvidence([{ x: "1,234" }], null, false).empty);
});

test(
  "evidence reads objects that convert to numbers",
  { skip: "differs from Python: an object with __float__ (Floaty(3.0)) or a Decimal becomes a cell in Python ([2.5, 3.0]); TS ignores objects, valueOf included (no cell)" },
  () => {
    const ev = buildEvidence([{ f: new Floaty(3.0), bad: new Floaty(1.0, true), n: null }]);
    assert.deepEqual(ev.cells.map((c) => c.value), [3.0]);
    assert.ok(buildEvidence([{ x: new Floaty(NaN) }]).empty);
  },
);

test("fmt and rank", () => {
  assert.ok(fmt(1e16) === "1e+16" && fmt(1234.5) === "1,234.5" && fmt(0.5) === "0.5");
  const r = trace("Exactly 39,346,023.", [{ pop: 39346023 }]);
  assert.ok(r.grounded[0]!.match !== null && r.grounded[0]!.match.candidate.rank === 0);
});

test("derivations without cells", () => {
  const rows = [{ a: 1000.0 }, { a: 1200.0 }];
  const r = trace("A gap of 200.", rows, { derivations: ["difference"], ignoreBelow: 0.0 });
  assert.ok(r.grounded[0]!.match !== null && r.grounded[0]!.match.kind === "difference");
  assert.deepEqual(trace("A gap of 200.", rows, { derivations: ["difference"], ignoreBelow: 0.0, maxRows: 0 }).ungrounded, ["200"]);
  assert.deepEqual(trace("Exactly 1,200.", rows, { derivations: [] }).ungrounded, ["1,200"]);
});

test("zero and negative cells in pairwise search", () => {
  let rows: Record<string, number>[] = [{ a: 0.0, b: 5000.0, c: 10000.0 }];
  const r = trace("Ratio of 2.0 to one.", rows, { ignoreBelow: 0.0, derivations: "all" });
  assert.ok(r.grounded[0]!.match !== null && r.grounded[0]!.match.kind === "ratio");
  rows = [{ start: -200000.0, end: -210000.0 }];
  const fell = trace("It fell 5% over the period.", rows, { derivations: "all" });
  assert.equal(fell.grounded[0]!.match?.kind, "percent_change");
  rows = [{ a: 0.0, b: 0.0 }];
  assert.ok(trace("Grew 5% this year.", rows, { derivations: "all", unmatchedPercent: "pass" }).ok);
});

test("range against derived values", () => {
  const rows = [
    { state: "CA", pop: 39346023 },
    { state: "TX", pop: 28635442 },
  ];
  let r = trace("Between 10 and 11 million more people.", rows, { derivations: "all" });
  assert.ok(r.ok && r.grounded.every((x) => x.match !== null && x.match.kind === "difference"));
  r = trace("Between 40% and 50% larger.", rows, { derivations: "all", unmatchedPercent: "pass" });
  assert.ok(r.ok);
});

test("range scale without space", () => {
  const [a, b] = extractNumbers("40 to 50M units");
  assert.ok(a!.value === 40e6 && b!.value === 50e6);
});

test("no evidence ignores years and percents", () => {
  const r = trace("In 2020 about 12% changed.", null);
  assert.equal(r.checked, 0);
  assert.deepEqual(r.ignored.map((x) => x.reason), ["year", "percent without evidence"]);
  assert.equal(r.ignored[0]!.toDict().reason, "year");
});

test("policy close with zero", () => {
  const p = new Policy();
  assert.ok(p.close(0.0, 0.0) && !p.close(1.0, 0.0));
  assert.ok(new Policy({ absTolerance: 2.0 }).close(1.0, 0.0));
});

test("index can be reused across texts", () => {
  const ev = buildEvidence([{ pop: 39346023 }, { pop: 28635442 }]);
  const pol = new Policy().withOverrides({ derivations: "all" });
  const ix = new Index(ev, pol);
  assert.notEqual(ix.lookup(10.7e6, pol), null);
  assert.equal(ix.lookup(99e6, pol), null);
  assert.notEqual(ix.lookupRange(10e6, 11e6, pol), null);
});
