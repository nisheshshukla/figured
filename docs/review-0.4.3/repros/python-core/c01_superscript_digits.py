"""before_call raises ValueError on an argument of four or more superscript digits: str.isdigit() is
True for them and int() rejects them."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for v in ("¹²³⁴⁵", "①②③④"):
    try:
        print(repr(v), "actual:", RunMonitor().before_call("lookup", {"order_id": v}).action, " expected: warn")
    except Exception as e:
        print(repr(v), "actual: RAISED", type(e).__name__, e, " expected: warn")
