// `arr.push(...big)` passes every element as a call argument; past ~125k elements V8 throws RangeError.
// usage: node F04_spread_rangeerror.ts <case>
import { RunMonitor } from "../../../../js/src/agents/index.ts";
import { trace } from "../../../../js/src/index.ts";
const CASES: Record<string, () => unknown> = {
  // store.ts records(): stack.push(...x) on a tool result holding one long JSON array (400 KB)
  "records": () => { const m = new RunMonitor({ ambiguousBefore: ["*"] }); m.user("refund it");
    m.toolResult("list", JSON.stringify(Array.from({ length: 200_000 }, (_, i) => i % 10)));
    m.toolResult("get", { orders: [{ id: "ORD-88213" }, { id: "ORD-88214" }] });
    return m.beforeCall("refund", { order_id: "ORD-88213" }).action; },
  // store.ts add(): src.numbers.push(...numberWords(head)) on a long user message
  "numberWords": () => { new RunMonitor().user("fifty, ".repeat(150_000)); return "ok"; },
  // monitor.ts beforeCall(): this.report_.checks.push(...checks) for a bulk call
  "checks": () => { const d = new RunMonitor().beforeCall("bulk", { ids: Array.from({ length: 200_000 }, (_, i) => "ORD-" + (100_000 + i)) }); return [d.action, d.checks.length]; },
  // monitor.ts beforeCall(): silent.push(...this.pureUnsourced(value)) for a pure tool
  "pure": () => new RunMonitor({ pureTools: ["calc"] }).beforeCall("calc", { expression: Array.from({ length: 200_000 }, (_, i) => 100000.5 + i).join(" + ") }).action,
  // evidence.ts buildEvidence(): sets.push(...results)
  "results": () => trace("250 units", null, { results: Array.from({ length: 200_000 }, () => [{ a: 1 }]) }).ok,
};
for (const [name, f] of Object.entries(CASES)) {
  if (process.argv[2] && process.argv[2] !== name) continue;
  try { console.log(`TS ${name}:`, JSON.stringify(f())); } catch (e: any) { console.log(`TS ${name}: THREW ${e.constructor.name}: ${e.message}`); }
}
