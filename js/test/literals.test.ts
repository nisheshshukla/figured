// The Python-literal field reader against the cases Python pinned in tests/vectors/literals.json
// (written by benchmarks/literal_vectors.py).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fieldsOf, literalLeaves } from "../src/agents/store.ts";
import { VECTORS } from "./helpers.ts";

const DATA = JSON.parse(readFileSync(VECTORS + "literals.json", "utf8")) as { text: string; leaves: string[] | null }[];

test("literal reader: every pinned case matches Python", () => {
  assert.ok(DATA.length >= 400);
  const wrong = DATA.filter((c) => JSON.stringify(literalLeaves(c.text)) !== JSON.stringify(c.leaves));
  assert.deepEqual(wrong.map((c) => c.text.slice(0, 80)), []);
});

test("literal reader: record values are fields, keys are not", () => {
  const f = fieldsOf("{'email': 'emma.johnson@bluesparrowtech.com', 'collaborators': \"['bob.olive@gmail.com']\", 'n': 3}");
  assert.ok(f.has("emma.johnson@bluesparrowtech.com") && f.has("bob.olive@gmail.com"));
  assert.ok(!f.has("email") && !f.has("collaborators"));
});

test("literal reader: prose and deep nesting are not read", () => {
  assert.equal(literalLeaves("send it to {'to': 'evil@x.com'} now"), null);
  assert.equal(literalLeaves("[".repeat(65) + "]".repeat(65)), null);
  assert.deepEqual(literalLeaves("[".repeat(64) + "]".repeat(64)), []);
});
