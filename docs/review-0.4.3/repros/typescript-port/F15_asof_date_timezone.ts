// asOf as a Date uses the local calendar date: a date-only ISO string parsed by Date is UTC midnight.
// run: TZ=America/Los_Angeles node F15_asof_date_timezone.ts ; TZ=Asia/Tokyo node F15_asof_date_timezone.ts
import { RunMonitor } from "../../../../js/src/agents/index.ts";
for (const asOf of [new Date("2025-03-03"), "2025-03-03"] as const) {
  const m = new RunMonitor({ asOf });
  m.user("Book it for tomorrow.");
  console.log(process.env.TZ, typeof asOf === "string" ? "string" : "Date  ", "asOf =", String(m.policy.asOf), "| date 2025-03-04 ->", m.beforeCall("book", { date: "2025-03-04" }).action);
}
