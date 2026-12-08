// TypeScript side of n01_as_of_slash_order.py. Run: node ts_n01.ts
import { RunMonitor } from "../../../../js/src/agents/index.ts";
for (const s of ["03/04/2026", "05/06/2026", "04/09/2026", "06/07/2026", "08/09/2026", "01/02/2026"]) {
  const m = new RunMonitor(null, { system: `Today is ${s}.` }); const a: any = (m as any).store.asOf;
  const [mm, dd] = [s.slice(0, 2), s.slice(3, 5)];
  m.user("Book it for tomorrow.");
  const next = `2026-${mm}-${String(Number(dd) + 1).padStart(2, "0")}`;
  console.log(`Today is ${s}: asOf=${a.year}-${String(a.month).padStart(2, "0")}-${String(a.day).padStart(2, "0")}; 'tomorrow' -> book(date=${next}) ${m.beforeCall("book", { date: next }).action}`);
}
