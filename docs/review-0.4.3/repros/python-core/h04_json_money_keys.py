"""A JSON list of dicts with distinct money-like keys is scanned keys x dicts: quadratic in the size of
one tool result."""
import json, time
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for n in (1000, 2000, 4000, 8000):
    payload = json.dumps([{f"price_{i}": 1.5} for i in range(n)])
    t = time.perf_counter()
    RunMonitor().tool_result("list_prices", payload)
    print(f"tool_result, {n} one-key dicts ({len(payload) // 1000} KB): actual {1000 * (time.perf_counter() - t):6.0f} ms   expected ~0.1 ms per KB")
