# asOf "auto": an ambiguous slash date in the system prompt is read differently by the two packages.
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor
m = RunMonitor(system="Today's date: 2/3/2025.")
m.user("Book it for tomorrow.")
d = m.before_call("book_flight", {"date": "2025-02-04"})
print("PY as_of =", m.store.as_of, "| action =", d.action, "|", d.reason() or "(no findings)")
