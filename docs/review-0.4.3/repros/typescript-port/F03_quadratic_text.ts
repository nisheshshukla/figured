// Unanchored `[class]+@` patterns (EMAIL in values.ts, the 4th alternative of NAMED in monitor.ts) rescan a
// long unbroken run from every position; indexTokens builds every underscore tail of a token. All quadratic.
import { RunMonitor } from "../../../../js/src/agents/index.ts";
const hex = (n: number) => "deadbeef".repeat(n / 8);
const CASES: [string, (n: number) => void][] = [
  ["beforeCall({content: <hex blob>})    ", (n) => { new RunMonitor().beforeCall("write_file", { path: "a.bin", content: hex(n) }); }],
  ["user(<hex blob>)                     ", (n) => new RunMonitor().user(hex(n))],
  ["assistant(<hex blob>)                ", (n) => { new RunMonitor().assistant(hex(n)); }],
  ["toolResult(<run of underscores>)     ", (n) => new RunMonitor().toolResult("fetch", "_".repeat(n))],
  ["user(<fullwidth digits １１１…>)       ", (n) => new RunMonitor().user("１".repeat(n))],
  ["checkRun assistant <function_calls>… ", (n) => { new RunMonitor().assistant("x"); import_checkRun("<function_calls>".repeat(n / 16)); }],
];
import { checkRun } from "../../../../js/src/agents/index.ts";
function import_checkRun(s: string) { checkRun([{ role: "assistant", content: s }], { checkText: false }); }
for (const [label, f] of CASES) {
  const times: string[] = [];
  for (const n of [12_800, 25_600, 51_200]) { const t = performance.now(); f(n); times.push(`${n / 1024}KB ${(performance.now() - t).toFixed(0)}ms`); }
  console.log("TS", label, times.join(" · "));
}
