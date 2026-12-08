import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor
d = RunMonitor().before_call("refund", "{NaN: 12345678}")
print("PY", [(c.where, c.kind, c.value) for c in d.checks])
