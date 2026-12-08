// Port of tests/test_extract.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { extractNumbers } from "../src/index.ts";

const values = (text: string) => extractNumbers(text).map((f) => f.value);
/** Python's round(): halves go to the even neighbour, so round(12.5) is 12. */
function pyRound(x: number): number {
  const r = Math.round(x);
  return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

test("scales, commas, decimals, and percent", () => {
  const figs = extractNumbers("About 39.3 million people (39,346,023), 12.5% of them, $78,350 income, in 2020.");
  assert.deepEqual(figs.map((f) => pyRound(f.value)), [39300000, 39346023, 12, 78350, 2020]);
  assert.ok(figs[2]!.isPercent && figs[3]!.isCurrency && figs[0]!.hasScale);
  assert.ok(figs[4]!.looksLikeYear && !figs[1]!.looksLikeYear);
});

const FORMS: [string, number[]][] = [
  ["1.2e6 dollars", [1200000.0]],
  ["2.5bn and 3k and 4M", [2.5e9, 3000.0, 4e6]],
  ["grew 12 percent", [12.0]],
  ["fell 3 percentage points", [3.0]],
  ["−4.5 million", [-4.5e6]],
  ["-1,200", [-1200.0]],
  ["2019-2020", [2019.0, 2020.0]],
  ["B01003e1 and 9bb930dc4b6b", []],
  ["ranks 1st and 22nd", []],
  ["$1,234.56", [1234.56]],
];
for (const [text, expected] of FORMS) {
  test(`forms: ${text}`, () => {
    assert.deepEqual(values(text), expected);
  });
}

test("spans point at the literal", () => {
  const text = "Roughly 39.3 million people.";
  const fig = extractNumbers(text)[0]!;
  assert.equal(text.slice(fig.start, fig.end), fig.literal);
  assert.equal(fig.literal, "39.3 million");
});

test("range shares scale and links partners", () => {
  const [a, b] = extractNumbers("between 39 and 40 million people");
  assert.ok(a!.value === 39e6 && a!.hasScale && a!.rangePartner === 40e6 && b!.rangePartner === 39e6);
  assert.deepEqual(a!.bounds, [39e6, 40e6]);
});

test("range shares percent", () => {
  const [a, b] = extractNumbers("10 to 12 percent of households");
  assert.ok(a!.isPercent && b!.isPercent && a!.isRange);
});

test("years are not ranges", () => {
  const [a, b] = extractNumbers("from 2019 to 2020");
  assert.ok(!a!.isRange && !b!.isRange);
});

test("percent sign without space and with space", () => {
  assert.deepEqual(extractNumbers("12% and 13 %").map((f) => f.isPercent), [true, true]);
});
