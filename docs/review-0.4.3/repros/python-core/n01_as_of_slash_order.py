"""The reference date read from 'Today is DD/MM/YYYY' is whichever reading a Python set yields first:
month-first for some dates, day-first for others. Stable for one build, arbitrary, and not what the
TypeScript port picks."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for s in ("03/04/2026", "05/06/2026", "04/09/2026", "06/07/2026", "08/09/2026", "01/02/2026"):
    m = RunMonitor(system=f"Today is {s}.")
    mm, dd = s[:2], s[3:5]
    reading = "month/day" if str(m.store.as_of) == f"2026-{mm}-{dd}" else "day/month"
    m.user("Book it for tomorrow.")
    day_after_md = f"2026-{mm}-{int(dd) + 1:02d}"  # tomorrow, reading the prompt month-first
    verdict = m.before_call("book", {"date": day_after_md}).action
    print(f"Today is {s}: as_of={m.store.as_of} ({reading}); 'tomorrow' -> book(date={day_after_md}) {verdict}   expected: one consistent reading")
