# Where the TypeScript package differs from Python

Both packages are held to the shared vectors in `tests/vectors/`, and on every one of them the TypeScript report equals Python's field by field. The differences below come from the languages themselves and do not appear in the vectors. Each was checked by running the same input through both.

## Values JavaScript cannot represent the way Python does

**`150.0` and `150` are the same number.** Python keeps a float written with `.0` as a float and prints it that way: `refund.amount=161.0 is not in context`. A JavaScript object `{ amount: 161.0 }` holds the number 161, so the message says `refund.amount=161`. Whether a value is found or flagged is unaffected; only how it is printed differs. JSON *strings* (tool-call arguments as a model returns them, tool results passed as text) are parsed the way Python parses them, so `"161.0"` there still prints as `161.0`.

**Integers above 2^53 lose precision.** A JSON number such as `12345678901234567890` becomes `12345678901234567168` in JavaScript before figured sees it. Python keeps the exact integer. IDs that long are almost always strings in practice; if yours are numbers, pass the raw JSON text rather than a parsed object.

**Integer-like object keys come first.** A JavaScript object lists keys such as `"20"` and `"10"` before other keys, in numeric order, whatever order they were written in. When figured parses JSON text itself it keeps the written order, as Python does. When it is given an object you already parsed (a tool result passed as an object, a transcript whose arguments are objects), the order is JavaScript's. Order only matters where two candidate sources tie: an explanation may then cite a different, equally valid pair of rows.

**Text positions are UTF-16 offsets.** `Figure.start` and `Figure.end` count UTF-16 code units, as JavaScript strings do; Python counts code points. They differ only after a character outside the Basic Multilingual Plane, such as an emoji: in `"🙂 costs $12"` the amount is at 9–12 in TypeScript and 8–11 in Python. Use them to slice the same string in the same language.

## Not ported

- **The `judge` extra** (sending a sample of answers to a model to check that a correct number is attached to the right claim). It calls a model API; in JavaScript, call your model SDK directly with the `Report`.
- **The command-line tool** (`figured "text" --rows rows.json`). Use the Python package for the CLI.
- **pandas DataFrames, DB-API cursors, and number-like objects as `rows`.** Python reads anything with `to_dict()` and `columns`, `fetchall()` and `description`, or `__float__` (such as `Decimal`). JavaScript has no common equivalent; pass an array of objects, an array of arrays, `{ columns, rows }`, or any iterable, with plain numbers (or BigInts) in the cells.

## Limits of the host language

**Very deeply nested argument strings.** Python's JSON parser gives up on a string nested about 1,000 levels deep, so the argument is kept as raw text and nothing in it is checked (`allow`). `JSON.parse` reads it, and the monitor then reports the part below 64 levels as `unchecked` (`warn`). The TypeScript verdict is the more cautious one.

## Naming

Options and methods are camelCase (`sourceRules`, `beforeCall`, `checkRun`); `toDict()` and `JSON.stringify(report)` keep Python's snake_case keys (`tool_calls`), so logs from both languages share one schema. `asOf` also accepts a JavaScript `Date` (its local calendar date) or a `"YYYY-MM-DD"` string.
