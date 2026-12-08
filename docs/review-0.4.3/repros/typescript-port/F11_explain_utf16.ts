import { RunMonitor } from "../../../../js/src/agents/index.ts";
const m = new RunMonitor(); const v = "customer-reference-AB123456🙂";
m.user("ref " + v); m.beforeCall("lookup", { ref: v });
const line = m.report().explain().split("\n")[1]!;
console.log("TS", JSON.stringify(line), "| well-formed:", (line as any).isWellFormed());
