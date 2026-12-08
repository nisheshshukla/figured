import sys, time; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor
order = {"id": "ORD-88213", "items": []}
order["items"] += [{"sku": "A1", "order": order}, {"sku": "B2", "order": order}]
dag = {"id": "ORD-88213"}
for i in range(40): dag = {"a": dag, "b": dag}
which = sys.argv[1]; t = time.time()
try:
    m = RunMonitor()
    if which == "result-cycle": m.tool_result("get_order", order)
    elif which == "args-cycle": m.before_call("refund", order)
    elif which == "args-shared": m.before_call("refund", dag)
    elif which == "result-shared": m.tool_result("get", dag)
    print(f"PY {which}: returned after {(time.time()-t)*1000:.0f}ms")
except BaseException as e: print(f"PY {which}: THREW {type(e).__name__}: {e} after {(time.time()-t)*1000:.0f}ms")
