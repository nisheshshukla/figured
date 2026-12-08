"""Digit runs longer than 4,300 characters hit CPython's int<->str limit: ValueError from user(),
before_call() (free-text argument, or an int argument), and tool_result() (an int in a dict)."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

big = "9" * 4301
def attempt(label, fn):
    try:
        fn(); print(f"{label:60} actual: returned")
    except Exception as e:
        print(f"{label:60} actual: RAISED {type(e).__name__}: {str(e)[:50]}  expected: returned")
attempt("user('<4301 digits> days later')", lambda: RunMonitor().user(big + " days later"))
attempt("user('move it by <4301 digits> days')", lambda: RunMonitor().user("move it by " + big + " days"))
attempt("before_call(send_email, body with a 4301-digit run)", lambda: RunMonitor().before_call("send_email", {"body": "Please see the reference number below for your records: " + big}))
attempt("before_call(ruled arg = 4301 digits)", lambda: RunMonitor(AgentPolicy.build(source_rules={"t.*": {"user"}})).before_call("t", {"ref": big}))
attempt("before_call(t, {'n': 10**5000})", lambda: RunMonitor().before_call("t", {"n": 10**5000}))
attempt("tool_result(t, {'n': 10**5000})", lambda: RunMonitor().tool_result("t", {"n": 10**5000}))
