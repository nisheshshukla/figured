// Arguments, tool results and rows that are not same-realm plain objects are treated as opaque leaves:
// the call is allowed with zero checks, and trace() reads zero evidence and reports OK.
import vm from "node:vm";
import { RunMonitor } from "../../../../js/src/agents/index.ts";
import { trace } from "../../../../js/src/index.ts";
const call = (args: unknown) => {
  const m = new RunMonitor({ blockUnsourced: ["refund.*"] });
  m.user("Refund my order ORD-88213 please.");
  const d = m.beforeCall("refund", args);
  return `${d.action}, ${d.checks.length} checks`;
};
class RefundArgs { order_id = "ORD-99999"; amount = 4999; }
console.log("plain object        :", call({ order_id: "ORD-99999", amount: 4999 }));
console.log("class instance      :", call(new RefundArgs()));
console.log("Map                 :", call(new Map<string, unknown>([["order_id", "ORD-99999"], ["amount", 4999]])));
console.log("other realm (vm)    :", call(vm.runInNewContext(`JSON.parse('{"order_id":"ORD-99999","amount":4999}')`)));
console.log("BigInt values       :", call({ order_id: 99999123456n, amount: 4999n }));
const rows = (r: unknown) => { const rep = trace("We sold 250 units.", r); return `ok=${rep.ok}, evidence cells=${rep.evidenceCells}`; };
class Row { units = 999; }
console.log("rows plain          :", rows([{ units: 999 }]));
console.log("rows class instance :", rows([new Row()]));
console.log("rows Map            :", rows([new Map([["units", 999]])]));
console.log("rows other realm    :", rows(vm.runInNewContext("[{ units: 999 }]")));
