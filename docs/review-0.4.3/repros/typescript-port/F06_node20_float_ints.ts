import { RunMonitor } from "../../../../js/src/agents/index.ts";
const m = new RunMonitor();
m.user("Book the trip for me.");
// a tool result as JSON text, the way a model API returns it: quantity 3.0 is a float, not a count
m.toolResult("get_quote", '{"price": 120.5, "quantity": 3.0, "passengers": 2}');
const d = m.beforeCall("pay", '{"amount": 361.5, "tip": 161.0}');
console.log(d.action, "|", d.reason());
console.log(JSON.stringify(d.checks.map((c) => c.toDict())));
