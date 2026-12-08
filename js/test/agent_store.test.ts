// Port of tests/test_agent_store.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { SourceStore, numbersIn } from "../src/agents/store.ts";
import { extractNumbers, scanValues } from "../src/extract.ts";
import { Policy } from "../src/policy.ts";
import { PyDate } from "../src/py.ts";

const TRICKY = [
  "40 to 50 million",
  "between 39 and 40 million people",
  "10 to 12 percent of households",
  "$5M-$10M raised",
  "-4.5 million and −3 bn",
  "12 T-shirts, 3k users, 1.2e6 rows",
  "from 2019 to 2020",
  "1,234.56 and 7 or 8k",
  "x-$5, - $5, a-5",
  "ORD-1234567 on 2026-10-15",
  "3 percentage points, 4 pct",
  "2nd place, 5 m tall",
];
for (const text of TRICKY) {
  test(`scanValues matches extractNumbers: ${text}`, () => {
    assert.deepEqual(scanValues(text), extractNumbers(text).map((f) => f.value));
  });
}

const only = (...kinds: string[]) => new Set(kinds);

function store(): SourceStore {
  return new SourceStore(new Policy({ maxRows: 40, maxCells: 60 }), new PyDate(2024, 5, 15));
}

test("phrases exact, composed, and missing", () => {
  const s = store();
  s.add("user", "user", 1, "Ship to 123   Elm\nStreet please, and keep unit 4B");
  const hit = s.find("phrase", "123 Elm Street");
  assert.ok(hit !== null && hit.how === "exact");
  s.add("tool", "tool:profile", 2, '{"line": "Suite 491"}');
  const composed = s.find("phrase", "Suite 491, 123 Elm");
  assert.ok(composed !== null && composed.how === "composed");
  assert.equal(s.find("phrase", "Suite 491, 123 Main"), null);
  assert.equal(s.find("phrase", "999 Nowhere Road"), null);
  assert.equal(s.find("phrase", "Main Street"), null);
});

test("dates: year inferred, filters, and shifts", () => {
  const s = store();
  s.add("user", "user", 1, "I fly on May 19 and want to move it a day later.");
  s.add("tool", "tool:res", 2, '{"date": "2024-06-01"}');
  const hit = s.find("date", "2024-05-19");
  assert.ok(hit !== null && hit.how === "date (year inferred from the reference date)");
  assert.equal(s.find("date", "2025-05-19"), null);
  assert.equal(s.find("date", "2024-06-01", only("user")), null);
  const shifted = s.find("date", "2024-06-02", only("tool"));
  assert.ok(shifted !== null && shifted.how === "derived:date shift (+1 days)");
  assert.equal(s.find("date", "2024-05-31", only("tool")), null);
  assert.equal(s.find("date", "2024-06-02", only("tool"), { shiftOk: false }), null);
  assert.equal(s.find("date", "2024-06-02", only("system")), null);
  assert.equal(s.find("date", "not a date"), null);
  s.add("tool", "tool:odd", 3, "on 02/30/2024");
  assert.equal(s.find("date", "2024-03-30"), null);
});

test("shift needs a year somewhere", () => {
  const s = new SourceStore(new Policy(), null);
  s.add("user", "user", 1, "Move my May 3 trip a day later.");
  assert.equal(s.find("date", "May 4"), null);
});

test("numbers: zero, filters, count, and digits", () => {
  const s = store();
  s.add("tool", "tool:quote", 1, '{"fee": 0, "price": 174, "ref": 1656367028}');
  s.add("user", "user", 2, "my zip is 98101");
  assert.equal(s.find("number", 522.0, null, { strict: true }), null);
  assert.equal(s.find("number", -174.0, null, { strict: true }), null);
  s.add("user", "user", 3, "it is for three people");
  assert.notEqual(s.find("number", 0.0), null);
  assert.equal(s.find("number", 174.0, only("user")), null);
  const exact = s.find("number", 174.0, only("tool"));
  assert.ok(exact !== null && exact.how === "exact");
  const count = s.find("number", 522.0, null, { strict: true });
  assert.ok(count !== null && count.how === "derived:count" && count.explanation.includes("× 3"));
  assert.notEqual(s.find("number", 98101.0, only("user")), null);
  assert.notEqual(s.find("number", 1656367028.0, only("tool:quote")), null);
  assert.equal(s.find("number", 98101.0, null, { strict: true }), null);
  assert.equal(s.find("number", 177.0, null, { strict: true }), null);
});

test("numbers derived with and without filters", () => {
  const s = store();
  s.add("tool", "tool:a", 1, '{"x": 1000, "y": 250}');
  s.add("tool", "tool:b", 2, '{"z": 40}');
  const total = s.find("number", 1290.0);
  assert.ok(total !== null && total.how === "derived:column_sum");
  const filteredTotal = s.find("number", 1250.0, only("tool:a"));
  assert.ok(filteredTotal !== null && filteredTotal.how === "derived:column_sum");
  const diff = s.find("number", 960.0);
  assert.ok(diff !== null && diff.how === "derived:difference");
  const again = s.find("number", 960.0);
  assert.ok(again !== null && again.how === "derived:difference");
  const filtered = s.find("number", 750.0, only("tool:a"));
  assert.ok(filtered !== null && filtered.how === "derived:difference");
  assert.equal(s.find("number", 960.0, only("tool:a")), null);
  assert.equal(s.find("number", 5.0, only("system")), null);
});

test("pair window and index cap", () => {
  const s = store();
  s.add("tool", "tool:big", 1, JSON.stringify({ v: Array.from({ length: 100 }, (_, i) => 1000 + i) }));
  const hit = s.find("number", 2150.0);
  assert.ok(hit !== null && hit.how === "derived:sum");
  const capped = new SourceStore(new Policy(), null, 31, 20);
  capped.add("tool", "tool:t", 1, '{"a": 1, "padding": "xxxxxxxxxxxxxxxx", "b": 777777}');
  assert.deepEqual(capped.sources[0]!.numbers, [1.0]);
  assert.notEqual(capped.find("number", 777777.0), null);
});

test("numbersIn handles bad and deep JSON", () => {
  assert.deepEqual(numbersIn('{"a": 1, "b": [2, "3.5 million", "1234567890"], "c": true}'), [[3.5e6, 1.0, 2.0], [], []]);
  const [nums, counts, groups] = numbersIn('{"prices": {"economy": 90}, "seats": 4, "note": "fee $1,250.50"}');
  assert.deepEqual([...new Set(nums)].sort((a, b) => a - b), [4.0, 90.0, 1250.5]);
  assert.deepEqual(counts, [4]);
  assert.deepEqual(groups, []);
  assert.deepEqual(numbersIn('{"items": [{"price": 1, "qty": 2}, {"price": 2.5}], "tax": 3}')[2], [[1.0, 2.5]]);
  assert.deepEqual(numbersIn('{"note": "$5 now, $7 later"}')[2], [[5.0, 7.0]]);
  assert.deepEqual(numbersIn("[not json 42, $7"), [[42.0, 7.0], [], []]);
  const deep = "[".repeat(100_000) + "]".repeat(100_000);
  assert.deepEqual(numbersIn(deep), [[], [], []]);
  const s = store();
  s.add("tool", "tool:x", 1, "");
  s.add("tool", "tool:x", 1, "", [3.0]);
  assert.equal(s.sources.length, 1);
});

test("taint, echoes, and pure tools", () => {
  const s = store();
  s.add("tool", "tool:get", 1, "Error: order #W9999999 not found, try #W1111111", null, { echoes: ["#W9999999"] });
  assert.equal(s.find("identifier", "#W9999999", null, { strict: true }), null);
  assert.notEqual(s.find("identifier", "#W1111111", null, { strict: true }), null);
  const mention = s.taintedMention("identifier", "#W9999999");
  assert.ok(mention !== null && mention.label === "tool:get");
  s.add("tool", "tool:calculate", 2, "413", null, { tainted: true });
  assert.equal(s.find("number", 413.0, null, { strict: true }), null);
  assert.notEqual(s.taintedMention("number", 413.0), null);
  s.add("tool", "tool:get", 3, '{"price": 12.5, "on": "2024-06-01"}', null, { echoes: ["12.5", "2024-06-01"] });
  assert.equal(s.find("number", 12.5, null, { strict: true }), null);
  assert.equal(s.find("date", "2024-06-01"), null);
});

test("prefix needs user digits and a seen shape", () => {
  const s = store();
  s.add("user", "user", 1, "Order 9502127 please");
  assert.equal(s.find("identifier", "#W9502127", null, { strict: true }), null);
  s.add("tool", "tool:list", 2, '{"orders": ["#W1234567"]}');
  const hit = s.find("identifier", "#W9502127", null, { strict: true });
  assert.ok(hit !== null && hit.how === "composed");
  assert.equal(s.find("identifier", "#W95021", null, { strict: true }), null);
  assert.equal(s.find("identifier", "#W9502127", only("tool"), { strict: true }), null);
});

test("counts from arrays and words", () => {
  const s = store();
  s.add("tool", "tool:res", 1, '{"passengers": [{"n": "a"}, {"n": "b"}, {"n": "c"}], "price": 174}');
  assert.ok(s.find("number", 522.0, null, { strict: true }) === null && !s.hasCount(3.0));
  s.add("tool", "tool:res", 2, '{"passengers": 3, "price": 174}');
  const hit = s.find("number", 522.0, null, { strict: true });
  assert.ok(hit !== null && hit.how === "derived:count" && s.hasCount(3.0) && !s.hasCount(2.5));
  const t = store();
  t.add("system", "system", 1, "Each passenger pays $50. Up to 9 passengers.");
  assert.equal(t.find("number", 450.0, null, { strict: true }), null);
});
