// TypeScript port, same inputs as h01..h04. Run: node ts_hang.ts
import { RunMonitor, checkRun } from "../../../../js/src/agents/index.ts";
const timed = (label: string, fn: () => void) => { const t = performance.now(); let r = ""; try { fn(); } catch (e: any) { r = " THREW " + e.constructor.name + ": " + String(e.message).slice(0, 50); } console.log(label.padEnd(62), (performance.now() - t).toFixed(0).padStart(7), "ms" + r); };
const N = 50_000;
console.log("=== h01_underscore_tails");
for (const n of [5000, 10000, 20000, 50000]) { const before = process.memoryUsage().heapUsed; const m = new RunMonitor();
  timed(`toolResult 'a_' x ${n / 2}`, () => m.toolResult("read_file", "a_".repeat(n / 2))); console.log("   heap growth MB:", ((process.memoryUsage().heapUsed - before) / 1e6).toFixed(0)); }
console.log("=== h02_quadratic_text");
timed("user('a' * 50000)", () => new RunMonitor().user("a".repeat(N)));
timed("user('1' * 20000)", () => new RunMonitor().user("1".repeat(20000)));
timed("user('you may ' * 6250)", () => new RunMonitor().user("you may ".repeat(N / 8)));
timed("assistant('a' * 50000)", () => new RunMonitor().assistant("a".repeat(N)));
timed("assistant('5 jan ' * 8333)", () => new RunMonitor().assistant("5 jan ".repeat(8333)));
timed("beforeCall(send_email, body='a' * 50000)", () => new RunMonitor().beforeCall("send_email", { body: "a".repeat(N) }));
timed("beforeCall(send_email, body='@' * 50000)", () => new RunMonitor().beforeCall("send_email", { body: "@".repeat(N) }));
timed("beforeCall(post, text=<50 KB base64url blob>)", () => new RunMonitor().beforeCall("post", { text: "data: " + "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo_-".repeat(Math.floor(N / 37)) }));
console.log("=== h03_system_cubic");
for (const n of [200, 400, 800]) timed(`system 'today' + ${n} blank lines`, () => new RunMonitor().system("Policy: orders can be cancelled today" + "\n".repeat(n) + "END"));
console.log("=== h04_json_money_keys");
for (const n of [1000, 2000, 4000, 8000]) { const payload = JSON.stringify(Array.from({ length: n }, (_, i) => ({ [`price_${i}`]: 1.5 }))); timed(`toolResult ${n} one-key dicts`, () => new RunMonitor().toolResult("list_prices", payload)); }
