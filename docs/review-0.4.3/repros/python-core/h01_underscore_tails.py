"""One tool result of 'a_a_a_...' costs O(n^2) time AND memory: every suffix of an underscore-joined
token is stored in the tails index. 50 KB -> ~2.5 s and ~630 MB retained. Not bounded by the 1 MB cap."""
import time, tracemalloc
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for n in (5_000, 10_000, 20_000, 50_000):
    tracemalloc.start()
    m = RunMonitor()
    t = time.perf_counter()
    m.tool_result("read_file", "a_" * (n // 2))
    ms = 1000 * (time.perf_counter() - t)
    mb = tracemalloc.get_traced_memory()[0] / 1e6
    tracemalloc.stop()
    print(f"tool_result of {n:6} chars: actual {ms:6.0f} ms, {mb:5.0f} MB retained   expected ~0.1 ms per KB, memory proportional to input")
    del m
