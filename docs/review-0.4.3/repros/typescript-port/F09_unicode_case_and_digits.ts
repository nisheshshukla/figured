import { RunMonitor } from "../../../../js/src/agents/index.ts";
function run(label: string, user: string, tool: string, args: unknown, system?: string) {
  try {
    const m = new RunMonitor(null, { system }); m.user(user); const d = m.beforeCall(tool, args);
    console.log(`TS ${label}: ${d.action} | ${JSON.stringify(d.checks.map((c) => [c.where, c.status, c.how]))}`);
  } catch (e: any) { console.log(`TS ${label}: THREW ${e.constructor.name}: ${e.message}`); }
}
run("birth date shifted (bırth)", "My date of bırth is 1990-01-01, and move the trip a day later.", "update_profile", { date_of_bırth: "1990-01-02" });
run("circled digits", "hello", "apply_code", { code: "AB①②③④⑤" });
run("NEXT FRİDAY", "NEXT FRİDAY please", "book", { date: "2025-03-07" }, "Today is 2025-03-03.");
