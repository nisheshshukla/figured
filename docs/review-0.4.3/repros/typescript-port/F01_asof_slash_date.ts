import { RunMonitor } from "../../../../js/src/agents/index.ts";
const m = new RunMonitor(null, { system: "Today's date: 2/3/2025." });
m.user("Book it for tomorrow.");
const d = m.beforeCall("book_flight", { date: "2025-02-04" });
console.log("TS asOf =", String(m.store.asOf), "| action =", d.action, "|", d.reason() || "(no findings)");
