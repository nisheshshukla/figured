// Port of tests/test_fuzz.py: whatever comes in, figured returns a verdict and never throws, and the
// same input always gives the same answer. Hypothesis is replaced by a seeded generator; the explicit
// cases are every input class an adversarial review found crashing in some version.
import { test } from "node:test";
import assert from "node:assert/strict";
import { trace } from "../src/index.ts";
import { AgentPolicy, RunMonitor, checkRun } from "../src/agents/index.ts";
import { Random } from "../src/py.ts";

const ACTIONS = ["allow", "warn", "confirm", "block"];
const ALPHABET = [
  ..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
  ..."0123456789".repeat(3),
  ..." \t\n.,:;-_/#@$%€£¥()[]{}\"'\\+*=<>!?&|~`^",
  "é", "ü", "ß", "東", "京", "№", "−", "–", " ", "​", "\u0000", "�", "😀", "\ud800", "年", "月", "日",
];
const FRAGMENTS = [
  "ORD-1234567", "#W9502127", "john@example.com", "https://example.com/a", "2024-05-19", "May 3, 2024",
  "tomorrow", "next Friday", "$1,250.50", "15%", "3.5 million", "1e999", "NaN", "Infinity", "two hundred",
  "credit_card_9513926", "a day later", "e.g. ABC123", "123 Elm Street", "between 40 and 50", "-0.0",
];

class Gen {
  private readonly r: Random;
  constructor(seed: number) {
    this.r = new Random(seed);
  }
  int(n: number): number {
    return Math.floor(this.r.random() * n);
  }
  pick<T>(xs: readonly T[]): T {
    return xs[this.int(xs.length)]!;
  }
  text(max: number): string {
    const len = this.int(max + 1);
    let s = "";
    while (s.length < len) s += this.r.random() < 0.15 ? this.pick(FRAGMENTS) : this.pick(ALPHABET);
    return s.slice(0, max);
  }
  number(): number | bigint {
    switch (this.int(8)) {
      case 0: return this.pick([NaN, Infinity, -Infinity, 0, -0, 5e-324, 1e308, -1e308]);
      case 1: return BigInt(Math.floor(this.r.uniform(-1, 1) * 2 ** 52)) * 10n ** BigInt(this.int(28)); // up to ~10**40
      case 2: return this.int(13);
      case 3: return Math.round(this.r.uniform(-1e6, 1e6) * 100) / 100;
      case 4: return this.r.uniform(-1e12, 1e12);
      default: return this.int(10_000_000_000);
    }
  }
  float(): number {
    return this.r.uniform(-1e9, 1e9);
  }
  scalar(): unknown {
    switch (this.int(6)) {
      case 0: return null;
      case 1: return this.r.random() < 0.5;
      case 2: return this.number();
      case 3: return new TextEncoder().encode(this.text(20));
      default: return this.text(60);
    }
  }
  jsonish(depth = 0): unknown {
    const roll = this.r.random();
    if (depth >= 3 || roll < 0.5) return this.scalar();
    const n = this.int(6);
    if (roll < 0.75) return Array.from({ length: n }, () => this.jsonish(depth + 1));
    const out: Record<string, unknown> = {};
    for (let i = 0; i < n; i++) out[this.text(12)] = this.jsonish(depth + 1);
    return out;
  }
}

const json = (v: unknown) => JSON.stringify(v, (_, x) => (typeof x === "bigint" ? x.toString() : x));

function feed(m: RunMonitor, text: string, output: unknown, args: unknown): string[] {
  m.system(text);
  m.user(text);
  m.assistant(text);
  m.toolResult("lookup", output, "c1");
  const d1 = m.beforeCall("act", args, "c2");
  m.toolResult("act", output, "c2");
  const d2 = m.beforeCall("act", args);
  return [d1.action, d2.action, json(m.report().toDict())];
}

test("monitor never throws and is deterministic", () => {
  const g = new Gen(20240519);
  for (let i = 0; i < 300; i++) {
    const text = g.text(400);
    const output = g.jsonish();
    const args = g.jsonish();
    const label = `case ${i}: ${json({ text, output, args }).slice(0, 300)}`;
    const policy = () => AgentPolicy.build({ sourceRules: { "act.*": ["user"] } });
    const first = feed(new RunMonitor(policy()), text, output, args);
    const second = feed(new RunMonitor(policy()), text, output, args);
    assert.deepEqual(first, second, label);
    assert.ok(first.slice(0, 2).every((a) => ACTIONS.includes(a)), label);
  }
});

// Found by this generator (seed 20240519, case 16). A stated rate ("15%") makes the strict amount
// check divide the argument by it, and 1e308 / 0.15 is Infinity: Python raised OverflowError and the
// TS bucket loop ran from Infinity forever. Both now skip a non-finite amount.
test(
  "an amount that overflows when divided by a stated rate",
  () => {
    const m = new RunMonitor();
    m.system("15%");
    assert.ok(ACTIONS.includes(m.beforeCall("act", { v: 1e308 }).action));
  },
);

// Found by a differential fuzz of Python 0.4.3 against HEAD. A money group's pair sums are indexed at
// ingest, and 1e308 + 1e308 is Infinity: Python raised OverflowError in tool_result, and TS filed the
// sum under an Infinity bucket. Both now skip a non-finite sum.
test("two amounts whose sum overflows", () => {
  const m = new RunMonitor();
  m.user("Pay the order.");
  m.toolResult("get_orders", [{ id: "A", total: 1e308 }, { id: "B", total: 1e308 }]);
  for (const v of [5, 1e308, -1e308]) {
    assert.ok(["allow", "warn"].includes(m.beforeCall("pay", { order_id: "A", amount: v }).action));
  }
});

test("trace never throws and is deterministic", () => {
  const g = new Gen(7);
  for (let i = 0; i < 200; i++) {
    const text = g.text(400);
    const rows = Array.from({ length: g.int(9) }, () => {
      const row: Record<string, unknown> = {};
      for (let k = g.int(7); k > 0; k--) {
        const key = g.text(8) || "k";
        const roll = g.int(4);
        row[key] = roll === 0 ? g.int(2 ** 31) - 2 ** 30 : roll === 1 ? g.pick([NaN, Infinity, -Infinity, g.float()]) : roll === 2 ? g.text(12) : null;
      }
      return row;
    });
    const label = `case ${i}: ${json({ text, rows }).slice(0, 300)}`;
    const a = trace(text, rows);
    const b = trace(text, rows);
    assert.deepEqual(json(a.toDict()), json(b.toDict()), label);
    const c = a.coincidence();
    assert.ok(c === null || (c >= 0 && c <= 1), label);
  }
});

test("malformed inputs from the reviews", () => {
  const m = new RunMonitor(null, { tools: ["not a dict", { name: "t" }, { function: {} }] });
  const bytes = (s: string) => Uint8Array.from(s, (c) => c.charCodeAt(0));
  m.system(null);
  m.user(bytes("bytes \xff\x00"));
  m.user(123);
  m.assistant(null);
  m.toolResult("t", bytes("\x00binary"));
  m.toolResult("t", { "1,2": "tuple key", 3: "int key" }); // Python: {(1, 2): ..., 3: ...}
  m.toolResult("t", { n: NaN, i: Infinity, big: 10n ** 400n }); // Python: 10**400
  m.toolResult("t", '{"n": NaN, "i": Infinity, "s": "1e999 and 550e8400-e29b-41d4-a716-446655440000"}');
  const deep: Record<string, any> = {};
  let node = deep;
  for (let i = 0; i < 10_000; i++) {
    node.x = {};
    node = node.x;
  }
  m.toolResult("t", deep);
  for (const args of [deep, { k: bytes("v"), "1,2": 3 }, "[".repeat(50_000), '"bare"', null, 7, [1, [2, [3]]], { amount: NaN }]) {
    assert.ok(ACTIONS.includes(m.beforeCall("t", args).action));
  }
  assert.ok(trace(new TextEncoder().encode("It was 5."), [{ a: 5 }]).ok);
  assert.equal(trace(null, [{ a: 5 }]).checked, 0);
  assert.ok(trace("5 and 10**400", [{ a: 10n ** 400n, b: NaN }]).checked >= 0);
  assert.ok(checkRun([], null, { onUnknown: "ignore" }).ok);
});

test("unicode and lookalikes", () => {
  const m = new RunMonitor(AgentPolicy.build({ sourceRules: { "send.*": ["user"] } }));
  m.user("Send to john@example.com, Zürich, 東京, order №12345.");
  assert.equal(m.beforeCall("send", { to: "john@example.com" }).action, "allow");
  assert.equal(m.beforeCall("send", { to: "j" + String.fromCodePoint(0x43e) + "hn@example.com" }).action, "block"); // Cyrillic o
  assert.equal(m.beforeCall("send", { to: "john@example.com" + String.fromCodePoint(0x200b) }).action, "block"); // zero-width space
  assert.equal(m.beforeCall("note", { city: "東京" }).action, "allow");
});

test("numbers at the edges of float", () => {
  const m = new RunMonitor();
  m.toolResult("t", { a: 1e308, b: 5e-324, c: -0.0, d: 0 });
  for (const v of [1e308, 5e-324, 0.0, -0.0, Infinity, -Infinity, NaN]) {
    assert.ok(["allow", "warn"].includes(m.beforeCall("t", { v }).action), String(v));
  }
});

// Found by the cross-language fuzz. 121 + 470 and 176 + 415 both make 591; Python cited whichever money
// key a set of key names yielded first, which changed with PYTHONHASHSEED. Both cite the first-seen key.
test("the same pair is cited as in Python: money keys in first-seen order", () => {
  const m = new RunMonitor();
  m.user("Pay it.");
  m.toolResult("get_orders", [{ price: 121, total: 176 }, { price: 470, total: 415 }]);
  m.beforeCall("pay", { amount: 591 });
  assert.equal(m.report().checks[0]!.explanation, "121 + 470 from the same source");
});
