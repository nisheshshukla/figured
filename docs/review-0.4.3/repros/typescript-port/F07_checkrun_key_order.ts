import { checkRun, RunMonitor } from "../../../../js/src/agents/index.ts";
const ARGS = '{"b": "ORD-11111", "20": "ORD-22222", "10": "ORD-33333"}';
const r = checkRun([{ role: "assistant", content: null, tool_calls: [{ id: "c1", type: "function", function: { name: "refund", arguments: ARGS } }] }]);
console.log("TS checkRun   :", JSON.stringify(r.checks.map((c) => c.where)));
console.log("TS beforeCall :", JSON.stringify(new RunMonitor().beforeCall("refund", ARGS).checks.map((c) => c.where)));
