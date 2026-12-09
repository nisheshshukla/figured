# Where the TypeScript package differs from Python

Both packages are held to the shared vectors in `tests/vectors/`, and on every one of them the TypeScript report equals Python's field by field. The differences below come from the languages themselves and do not appear in the vectors. Each was checked by running the same input through both.

## Values JavaScript cannot represent the way Python does

**`150.0` and `150` are the same number.** Python keeps a float written with `.0` as a float and prints it that way: `refund.amount=161.0 is not in context`. A JavaScript object `{ amount: 161.0 }` holds the number 161, so the message says `refund.amount=161`. Whether a value is found or flagged is unaffected; only how it is printed differs. JSON *strings* (tool-call arguments as a model returns them, tool results passed as text) are parsed the way Python parses them, so `"161.0"` there still prints as `161.0`.

**Integers above 2^53 in objects lose precision.** A JavaScript number such as `12345678901234567890` is already `12345678901234567168` before figured sees it; Python keeps the exact integer. JSON *text* is read exactly: tool-call arguments passed as a string, tool results passed as text, and transcripts given to `checkRun` keep every digit (on Node 22 and later, which give `JSON.parse` the source text), and like Python the monitor checks such an integer as an identifier. In an object you build yourself, pass a `BigInt` or a string.

**Integer-like object keys come first.** A JavaScript object lists keys such as `"20"` and `"10"` before other keys, in numeric order, whatever order they were written in. When figured parses JSON text itself it keeps the written order, as Python does. When it is given an object you already parsed (a tool result passed as an object, a transcript whose arguments are objects), the order is JavaScript's. Order only matters where two candidate sources tie: an explanation may then cite a different, equally valid pair of rows.

**Text positions are UTF-16 offsets.** `Figure.start` and `Figure.end` count UTF-16 code units, as JavaScript strings do; Python counts code points. They differ only after a character outside the Basic Multilingual Plane, such as an emoji: in `"🙂 costs $12"` the amount is at 9–12 in TypeScript and 8–11 in Python. Use them to slice the same string in the same language.

## Not ported

- **The `judge` extra** (sending a sample of answers to a model to check that a correct number is attached to the right claim). It calls a model API; in JavaScript, call your model SDK directly with the `Report`.
- **The command-line tool** (`figured "text" --rows rows.json`). Use the Python package for the CLI.
- **pandas DataFrames, DB-API cursors, and number-like objects as `rows`.** Python reads anything with `to_dict()` and `columns`, `fetchall()` and `description`, or `__float__` (such as `Decimal`). JavaScript has no common equivalent; pass an array of objects, an array of arrays, `{ columns, rows }`, or any iterable, with plain numbers (or BigInts) in the cells.

## Limits of the host language

**Very deeply nested argument strings.** Python up to 3.13 cannot parse a JSON string nested about 1,000 levels deep, so it reports the whole argument as too deep to check (`where` is the tool name). `JSON.parse` reads it, and the walk stops at 64 levels, so the same `unchecked` finding (`warn`) names the path where it stopped.

**IDs of thousands of parts.** To say which other IDs of the same shape a source holds (the note on a `confirm` finding, and confirmation binding), figured builds a pattern from the ID. V8 refuses a pattern built from an ID of about 5,000 letter and digit runs; TypeScript then finds no alternatives where Python could find some.

**Node 20.** The package declares Node 22 or later. On Node 20 it imports and runs, but `JSON.parse` there has no access to the source text, so integers above 2^53 in JSON text lose precision as they do in objects.

## Adapters

- **`confirm` callbacks are synchronous**, as in Python: a callback that returns a Promise is not awaited. For an asynchronous prompt use the framework's own flow (`ask` in the Claude hook, AI SDK 7's `toolApproval`).
- **The OpenAI Agents adapter keys runs by `RunContext`** (Python: the run's usage object), and reads the run's input when each agent starts, since tool guardrails in the JavaScript SDK do not see it.
- **The AI SDK adapter has no Python counterpart.**
- **The MCP proxy's shared log** lives in `os.tmpdir()`, which reads `TMPDIR`, `TMP` and `TEMP` in a different order than Python's `tempfile.gettempdir()` when several are set; with only `TMPDIR` set (the usual case on macOS and Linux) both use the same directory.

## Audit log

- **A file path goes through `openAuditLog(path)` from `@nisheshshukla/figured/node`.** Python's `AuditLog(path)` opens the file itself; `new AuditLog(...)` in TypeScript takes a callback or a writer, so the core entries import nothing from Node. The file is opened the same way (append, created 0600), and each line is one synchronous write. A writer that is a Node stream buffers as streams do; Python flushes after every line.
- **A float read as `150.0` prints as `150` in an entry's `value`**, as in `toDict()` (see above). With `redact: true` the hash is taken of the value as Python prints it (`150.0`), so redacted lines are byte-identical; the shared vectors compare them.
- **No lock.** Python's `AuditLog` takes a lock around `seq`; a JavaScript log is used from one thread.

## Arithmetic

- **A list total that overflows.** With three or more amounts near the float limit in one list, Python's `math.fsum` raises `OverflowError` (out of `tool_result`); TypeScript offers no total for that list and goes on. Totals that do not overflow are computed exactly as `math.fsum` computes them (`fsum` in `py.ts`).

## Evals

- **The `figured eval` command line is in the Python package only.** It reads files and folders, which the TypeScript core does not do. `evaluateCase`, `grading`, the promptfoo assertion (`@nisheshshukla/figured/promptfoo`) and the test assertions (`@nisheshshukla/figured/testing`) are ported and give the same results; `tests/vectors/evals.json` holds them to it. Trace options in a case's `options` or a promptfoo `config.options` are camelCase in TypeScript (`relTolerance`) and snake_case in Python (`rel_tolerance`).

## Naming

Options and methods are camelCase (`sourceRules`, `beforeCall`, `checkRun`); `toDict()` and `JSON.stringify(report)` keep Python's snake_case keys (`tool_calls`), so logs from both languages share one schema. `asOf` also accepts a JavaScript `Date` (its local calendar date) or a `"YYYY-MM-DD"` string.
