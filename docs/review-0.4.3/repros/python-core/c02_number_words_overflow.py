"""user() and system() raise OverflowError on a run of English number words ('hundred hundred ...'):
the value is built as a Python int and converted with float()."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

text = "I want " + "hundred " * 160 + "refunds"
for name in ("user", "system"):
    try:
        getattr(RunMonitor(), name)(text)
        print(f"{name}(): actual: returned  expected: returned")
    except Exception as e:
        print(f"{name}(): actual: RAISED {type(e).__name__}: {e}  expected: returned")
try:
    check_run([{"role": "user", "content": text}])
    print("check_run: returned")
except Exception as e:
    print(f"check_run: actual: RAISED {type(e).__name__}  expected: a report")
