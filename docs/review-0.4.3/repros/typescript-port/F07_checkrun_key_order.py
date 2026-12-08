# checkRun on an OpenAI transcript whose arguments are a JSON string with integer-like keys.
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import check_run, RunMonitor
ARGS = '{"b": "ORD-11111", "20": "ORD-22222", "10": "ORD-33333"}'
r = check_run([{"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "refund", "arguments": ARGS}}]}])
print("PY check_run  :", [c.where for c in r.checks])
print("PY before_call:", [c.where for c in RunMonitor().before_call("refund", ARGS).checks])
