import { RunMonitor } from "../../../../js/src/agents/index.ts";
import { fnmatch } from "../../../../js/src/py.ts";
try {
  const m = new RunMonitor({ ignore: ["create_order.items[].options[]"] }); // constructing is fine
  const d = m.beforeCall("create_order", { items: [{ options: ["gift-wrap-2024"] }] });
  console.log("TS", d.action, "|", d.reason());
} catch (e: any) { console.log("TS beforeCall THREW", e.constructor.name + ":", e.message); }
for (const [name, pat] of [["a]b", "a[]]b"], ["a-b", "a[z-a]b"], ["a]", "a[]-a]"]] as const) {
  try { console.log("TS fnmatch", JSON.stringify([name, pat]), fnmatch(name, pat)); } catch (e: any) { console.log("TS fnmatch", JSON.stringify([name, pat]), "THREW", e.message); }
}
