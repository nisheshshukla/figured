// Port of tests/test_hostile.py. Hostile input: nothing an agent, a tool, or a user can send makes figured
// throw, and no input makes it take superlinear time. Every case here once threw or ran for seconds; see
// docs/review-0.4.3.md (H1 to H7). Python-only values have JavaScript stand-ins: BigInt for huge ints,
// Set and Map for set, frozenset and non-string dict keys, Uint8Array for bytes; Decimal and Fraction have
// none and are dropped, and naive_sum is JavaScript's own left-to-right addition.
import { test } from "node:test";
import assert from "node:assert/strict";
import { trace } from "../src/index.ts";
import { AgentPolicy, RunMonitor, checkRun } from "../src/agents/index.ts";
import { datePeriods, extractTextValues, parseDates } from "../src/agents/values.ts";
import { fold, PyDate } from "../src/py.ts";

class Obj {
  x = "ORD-99999";
}

function cycle(): Record<string, unknown> {
  const d: Record<string, unknown> = { id: "ORD-1" };
  d.self = d;
  return d;
}

function selfList(): unknown[] {
  const lst: unknown[] = [1];
  lst.push(lst);
  return lst;
}

function dag(): Record<string, unknown> {
  // 40 levels of sharing: written out in full it is 2**40 nodes
  let d: Record<string, unknown> = { v: "ORD-123456" };
  for (let i = 0; i < 40; i++) d = { a: d, b: d };
  return d;
}

const n9 = "9".repeat(5000);
const STRINGS = [
  "¹²³⁴⁵", "①②③④", "ORD-¹²³", "１２３４５", "١٢٣٤٥", // digits int() refuses or reads differently
  "hundred ".repeat(160), "one hundred thousand million billion ".repeat(40), // number words past float range
  n9, "move it by " + n9 + " days", n9 + " days later", // past int()'s 4,300 digits
  "x".repeat(10) + n9 + "@a.com", "today is " + n9, "$" + "9".repeat(400), "9".repeat(400) + "%",
  // letters Python's case-insensitive regexes read as ASCII
  "NEXT FRİDAY", "bırth", "ſunday", "ſep 5 jan", "5 ſettembre", "janvıer 5", "two weekſ later",
  "\x00", "\ud800", "Today is 99/99/9999", "Today is 2025-02-30", "the 99th of next month",
  "end of the month", "9999-12-31 tomorrow", "0001-01-01 yesterday", "1e999", "-1e999", "nan", "inf",
  "a day later ".repeat(10), "in 9999999999 days", "Dec 31, 9999 a day later", "€1,23,456", "1.234,56",
]; // prettier-ignore

const VALUES: (() => unknown)[] = [
  () => 10n ** 5000n, () => -(10n ** 5000n), () => Infinity, () => NaN, () => -0, () => 2n ** 64n,
  () => new Date(8.64e15), () => new Uint8Array([0xff, 0xfe]), () => new Uint8Array([97, 98]), () => [1, 2],
  () => new Set([1, 2]), () => new Set([3]), () => new Obj(), cycle, selfList, dag,
  () => Array.from({ length: 200_000 }, (_, i) => i),
  () => Object.fromEntries(Array.from({ length: 50_000 }, (_, i) => [String(i), i])),
  () => new Map<unknown, string>([[1, "a"], [null, "b"], [[1, 2], "c"], [2.5, "d"]]),
  () => ({ ["k".repeat(100_000)]: 1 }), () => null, () => true, () => "", () => [], () => ({}),
]; // prettier-ignore

const RULES = AgentPolicy.build({ sourceRules: { "t.*": ["user"] }, blockUnsourced: ["t.*"] });

function monitors(): RunMonitor[] {
  return [new RunMonitor(), new RunMonitor(RULES), new RunMonitor(null, { system: "Today's date is 2025-06-01." })];
}

STRINGS.forEach((s, i) => {
  test(`strings never throw ${i}`, () => {
    for (const m of monitors()) {
      m.system(s);
      m.user(s);
      m.assistant(s);
      m.toolResult("t", s);
      m.beforeCall("t", { v: s, body: s + " ".repeat(90) });
      m.beforeCall("t", s);
      m.report().toDict();
      m.report().explain();
    }
    checkRun([{ role: "system", content: s }, { role: "user", content: s }]);
    trace(s, [{ a: 1000 }]);
    trace("It was 1,000.", [{ a: s }]);
  });
});

VALUES.forEach((make, i) => {
  test(`values never throw ${i}`, () => {
    for (const m of monitors()) {
      m.toolResult("t", make());
      m.beforeCall("t", { v: make() });
      m.beforeCall("t", make());
      m.report().toDict();
      m.report().explain();
    }
    trace("It was 1,000 and 2,000.", [{ a: make() }, { a: 1000 }]);
    trace("It was 1,000.", make() as never);
    checkRun(make() as never, null, { onUnknown: "ignore" });
  });
});

const RAGGED: unknown[] = [
  [{ a: 3000 }, null],
  [{ a: 3000 }, [2, 3]],
  [[3000, 2], 3],
  [3, 4],
  "abc",
  [{ a: 1 }, { b: "x" }],
  [[]],
  [{}],
];
RAGGED.forEach((rows, i) => {
  test(`ragged rows never throw ${i}`, () => {
    trace("It was 3,000.", rows as never);
  });
});

const keys = (s: Iterable<readonly unknown[]>) => [...s].map((k) => JSON.stringify(k)).sort();

test("case-folded words read as their ASCII forms", () => {
  // Python's case-insensitive regexes match these four letters as ASCII; lookups must agree
  assert.ok(fold("ſunday") === "sunday" && fold("janvİer") === "janvier" && fold("Kelvin") === "kelvin");
  const asOf = new PyDate(2024, 5, 1);
  assert.deepEqual(keys(parseDates("ſunday", asOf)), keys([[2024, 5, 5], [2024, 5, 12], [2024, 4, 28]]));
  assert.deepEqual(keys(parseDates("5 ſettembre")), keys([[null, 9, 5]]));
  assert.ok(datePeriods("ſep 5 jan").has(null, 1, 1));
  assert.deepEqual(extractTextValues("ſep 5 jan").map((v) => v.literal), ["5 jan"]);
});

test("caps report what was not checked", () => {
  let m = new RunMonitor();
  const d = m.beforeCall("t", { ids: Array.from({ length: 20_000 }, (_, i) => `ORD-${i}`) });
  assert.ok(d.findings.some((f) => f.type === "unchecked"));
  m.assistant(Array.from({ length: 3_000 }, (_, i) => `ORD-${100_000 + i}`).join(" "));
  assert.ok(m.report().findings.some((f) => f.type === "unchecked"));
  m = new RunMonitor();
  const d2 = m.beforeCall("t", { body: Array.from({ length: 3_000 }, (_, i) => `ORD-${100_000 + i}`).join(" ") });
  assert.ok(d2.findings.some((f) => f.type === "unchecked"));
});

test("as-of reads slash dates month first", () => {
  assert.equal(String(new RunMonitor(null, { system: "Today is 04/09/2026." }).store.asOf), "2026-04-09");
});

test("sums add left to right", () => {
  // Python now adds this way too (naive_sum); Python 3.12's compensated sum() would give 1.0
  let total = 0;
  for (let i = 0; i < 10; i++) total += 0.1;
  assert.equal(total, 0.9999999999999999);
});

// --- time: every entry point is linear in its input ---------------------------------------------------

const UNITS = ["a@", "a.", "a@a.", "a_1_", "1 1 ", "5 to ", "1 day ", "ORD-1 ", "$1", "1-", "May ", "may ", "ſun "];

const ENTRY: Record<string, (s: string) => unknown> = {
  user: (s) => new RunMonitor().user(s),
  system: (s) => new RunMonitor().system(s),
  assistant: (s) => new RunMonitor().assistant(s),
  toolResult: (s) => new RunMonitor().toolResult("get", s),
  beforeCall: (s) => new RunMonitor().beforeCall("send", { body: s, order_id: s }),
  beforeCallRule: (s) => new RunMonitor(RULES).beforeCall("t", { to: s, body: s }),
  checkRun: (s) => checkRun(["system", "user", "assistant"].map((role) => ({ role, content: s }))),
  trace: (s) => trace(s, [{ a: 5000, b: 7000 }]),
};

function seconds(f: (s: string) => unknown, s: string): number {
  let best = Infinity;
  for (let i = 0; i < 2; i++) {
    const t = performance.now();
    f(s);
    best = Math.min(best, (performance.now() - t) / 1000);
  }
  return best;
}

for (const [entry, f] of Object.entries(ENTRY)) {
  test(`entry point ${entry} is linear`, () => {
    for (const unit of UNITS) {
      const [small, large] = [20_000, 40_000].map((n) => unit.repeat(Math.floor(n / unit.length) + 1).slice(0, n));
      const tSmall = seconds(f, small!);
      const tLarge = seconds(f, large!);
      assert.ok(tLarge < 2.0, `${entry} on ${JSON.stringify(unit)}: ${tLarge.toFixed(2)}s for 40K chars`);
      // doubling the input may at most roughly double the time (with slack for noise on tiny timings)
      assert.ok(tLarge < 3.5 * tSmall + 0.02, `${entry} on ${JSON.stringify(unit)}: ${tSmall.toFixed(3)}s -> ${tLarge.toFixed(3)}s`);
    }
  });
}

test("shared references do not explode", () => {
  const m = new RunMonitor();
  const t = performance.now();
  m.toolResult("t", dag());
  m.beforeCall("t", dag());
  assert.ok(performance.now() - t < 1000);
});

test("a URL too long for a built regex still matches with another scheme", () => {
  // TypeScript only: V8 refuses a pattern built from a 200 KB address, so the scheme-insensitive
  // match is a scan; Python gives the same verdict
  const path = Array.from({ length: 20_000 }, (_, i) => `seg${i}`).join("/");
  const m = new RunMonitor(new AgentPolicy({ autoRules: false }));
  m.toolResult("search", `see http://docs.example.com/${path} for details`);
  const d = m.beforeCall("share_link", { url: `https://www.docs.example.com/${path}` });
  assert.equal(d.action, "allow");
  assert.equal(d.checks[0]!.how, "normalized");
  // under the derived rule for a URL passed to a tool that writes, it is found there, and blocked
  const r = new RunMonitor();
  r.toolResult("search", `see http://docs.example.com/${path} for details`);
  const v = r.beforeCall("share_link", { url: `https://www.docs.example.com/${path}` });
  assert.ok(v.action === "block" && v.checks[0]!.how === "normalized" && v.reason().includes("came from tool:search"));
});
