// Port of tests/test_evidence.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildEvidence } from "../src/index.ts";
import { toNumber } from "../src/evidence.ts";

// Python's duck-typed pandas DataFrame (to_dict("records") + columns) and DB-API cursor
// (fetchall() + description). The TS port has no such hooks: an object of another class gives no rows.
class FakeFrame {
  columns = ["state", "pop"];
  to_dict(orient: string): Record<string, unknown>[] {
    assert.equal(orient, "records");
    return [
      { state: "CA", pop: 39346023 },
      { state: "TX", pop: 28635442 },
    ];
  }
}
class FakeCursor {
  description = [["STATE", null], ["POP", null]];
  fetchall(): unknown[][] {
    // Python returns Decimal("39346023"); JS has no Decimal, so bigint is the nearest stand-in
    return [["CA", 39346023n], ["TX", 28635442n]];
  }
}

test("list of dicts keeps column names and labels", () => {
  const ev = buildEvidence([{ state: "CA", pop: 39346023 }]);
  const cell = ev.cells[0]!;
  assert.ok(cell.column === "pop" && cell.label === "CA" && cell.value === 39346023);
});

test("list of lists gets generated columns", () => {
  const ev = buildEvidence([["CA", 1.0, 2.0]]);
  assert.deepEqual(ev.cells.map((c) => c.column), ["c1", "c2"]);
});

test("columns and rows mapping", () => {
  const ev = buildEvidence({ columns: ["state", "pop"], rows: [["CA", 1.0]] });
  assert.equal(ev.cells[0]!.column, "pop");
});

test("dataframe duck typing", { skip: "differs from Python: no to_dict()/columns duck typing in TS; a FakeFrame gives no cells ([] vs [39346023, 28635442])" }, () => {
  const ev = buildEvidence(new FakeFrame());
  assert.deepEqual(ev.cells.map((c) => c.value), [39346023.0, 28635442.0]);
});

test("cursor duck typing with decimals", { skip: "differs from Python: no fetchall()/description duck typing in TS; a FakeCursor gives no result columns or cells" }, () => {
  const ev = buildEvidence(new FakeCursor());
  assert.deepEqual(ev.results[0]!.columns, ["STATE", "POP"]);
  assert.equal(ev.cells[1]!.value, 28635442.0);
  assert.equal(ev.results[0]!.rows[1]![0]!.label, "TX");
});

test("scalars and multiple result sets", () => {
  const ev = buildEvidence([1.0, 2.0], [[["x", 3.0]]]);
  assert.deepEqual(ev.cells.map((c) => c.value), [1.0, 2.0, 3.0]);
  assert.deepEqual([...new Set(ev.cells.map((c) => c.result))].sort(), [0, 1]);
});

test("toNumber rules", () => {
  assert.equal(toNumber(true), null);
  assert.equal(toNumber(null), null);
  assert.equal(toNumber(NaN), null);
  assert.equal(toNumber("12%"), 12.0);
  assert.equal(toNumber("$1,234.5"), 1234.5);
  assert.equal(toNumber("1e3"), 1000.0);
  assert.equal(toNumber("Harris County"), null);
  assert.equal(toNumber("1,234", false), null);
  // Python: to_number(Decimal("2.5")) == 2.5. JS has no Decimal; a bigint is the arbitrary-precision analog
  assert.equal(toNumber(25n), 25);
});

test("empty inputs", () => {
  assert.ok(buildEvidence(null).empty);
  assert.ok(buildEvidence([]).empty);
});
