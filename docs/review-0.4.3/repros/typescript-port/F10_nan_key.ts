import { RunMonitor } from "../../../../js/src/agents/index.ts";
const d = new RunMonitor().beforeCall("refund", "{NaN: 12345678}");
console.log("TS", JSON.stringify(d.checks.map((c) => [c.where, c.kind, c.value])));
