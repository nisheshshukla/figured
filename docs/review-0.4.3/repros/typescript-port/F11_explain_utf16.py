import sys, json; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor
m = RunMonitor(); v = "customer-reference-AB123456🙂"
m.user("ref " + v); m.before_call("lookup", {"ref": v})
print("PY", json.dumps(m.report().explain().split("\n")[1]))
