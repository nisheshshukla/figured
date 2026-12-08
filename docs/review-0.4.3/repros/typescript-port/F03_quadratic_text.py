import sys, time; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run
hexs = lambda n: "deadbeef" * (n // 8)
CASES = [
    ("beforeCall({content: <hex blob>})    ", lambda n: RunMonitor().before_call("write_file", {"path": "a.bin", "content": hexs(n)})),
    ("user(<hex blob>)                     ", lambda n: RunMonitor().user(hexs(n))),
    ("assistant(<hex blob>)                ", lambda n: RunMonitor().assistant(hexs(n))),
    ("toolResult(<run of underscores>)     ", lambda n: RunMonitor().tool_result("fetch", "_" * n)),
    ("user(<fullwidth digits １１１…>)       ", lambda n: RunMonitor().user("１" * n)),
    ("checkRun assistant <function_calls>… ", lambda n: check_run([{"role": "assistant", "content": "<function_calls>" * (n // 16)}], AgentPolicy.build(check_text=False))),
]
for label, f in CASES:
    times = []
    for n in (12800, 25600, 51200):
        t = time.time(); f(n); times.append(f"{n // 1024}KB {(time.time() - t) * 1000:.0f}ms")
    print("PY", label, " · ".join(times), flush=True)
