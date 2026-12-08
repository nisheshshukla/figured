import sys, json; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy
from figured import trace
def records():
    m = RunMonitor(AgentPolicy.build(ambiguous_before=["*"])); m.user("refund it")
    m.tool_result("list", json.dumps([i % 10 for i in range(200000)]))
    m.tool_result("get", {"orders": [{"id": "ORD-88213"}, {"id": "ORD-88214"}]})
    return m.before_call("refund", {"order_id": "ORD-88213"}).action
def number_words(): RunMonitor().user("fifty, " * 150000); return "ok"
def checks():
    d = RunMonitor().before_call("bulk", {"ids": ["ORD-%d" % (100000 + i) for i in range(200000)]}); return [d.action, len(d.checks)]
def pure(): return RunMonitor(AgentPolicy.build(pure_tools=["calc"])).before_call("calc", {"expression": " + ".join(str(100000.5 + i) for i in range(200000))}).action
def results(): return trace("250 units", None, results=[[{"a": 1}] for _ in range(200000)]).ok
for name, f in [("records", records), ("numberWords", number_words), ("checks", checks), ("pure", pure), ("results", results)]:
    try: print(f"PY {name}:", json.dumps(f()))
    except Exception as e: print(f"PY {name}: THREW {type(e).__name__}: {e}")
