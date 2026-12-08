// Plain objects with back-references (order <-> items) or shared sub-objects: the walk is depth-limited
// but not breadth-limited, so it is exponential. usage: node F05_cyclic_and_shared.ts <case>   (run each under a timeout)
import { RunMonitor } from "../../../../js/src/agents/index.ts";
const order: any = { id: "ORD-88213", items: [] };
order.items.push({ sku: "A1", order }, { sku: "B2", order });
let dag: any = { id: "ORD-88213" };
for (let i = 0; i < 40; i++) dag = { a: dag, b: dag }; // no cycle: 40 levels, each child referenced twice
const which = process.argv[2];
const t = performance.now();
try {
  const m = new RunMonitor();
  if (which === "result-cycle") m.toolResult("get_order", order);
  else if (which === "args-cycle") m.beforeCall("refund", order);
  else if (which === "args-shared") m.beforeCall("refund", dag);
  else if (which === "result-shared") m.toolResult("get", dag);
  else if (which === "single-cycle") { const a: any = { id: "ORD-1" }; a.self = a; m.toolResult("t", a); console.log(m.beforeCall("x", a).action); }
  console.log(`TS ${which}: returned after ${(performance.now() - t).toFixed(0)}ms`);
} catch (e: any) { console.log(`TS ${which}: THREW ${e.constructor.name}: ${e.message} after ${(performance.now() - t).toFixed(0)}ms`); }
