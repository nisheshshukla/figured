// `null` where an options object is optional (common from JSON configs and `opts ?? null` call sites).
import { RunMonitor, checkRun } from "../../../../js/src/agents/index.ts";
import { trace } from "../../../../js/src/index.ts";
const t = (label: string, f: () => unknown) => { try { console.log(label, "=>", f()); } catch (e: any) { console.log(label, "THREW", e.constructor.name + ":", e.message); } };
t("trace(text, rows, null)", () => trace("250 units", [{ a: 250 }], null as any).ok);
t("new RunMonitor(null, null)", () => new RunMonitor(null, null as any).step);
t("checkRun(msgs, null, null)", () => checkRun([{ role: "user", content: "hi" }], null, null as any).ok);
t("new RunMonitor(undefined, undefined)", () => new RunMonitor(undefined, undefined).step);
