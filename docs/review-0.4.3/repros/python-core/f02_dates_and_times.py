"""Everyday ways of writing a date or time that the reader misses, flagging a correct call."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

SYS = "You are a booking agent. Today is 2025-05-01."
cases = [
    ("Move my appointment to 5/20 please.", "reschedule", {"date": "2025-05-20"}),
    ("Move my appointment to the 20th please.", "reschedule", {"date": "2025-05-20"}),
    ("Move my appointment to 05-20-2025 please.", "reschedule", {"date": "2025-05-20"}),
    ("Move my appointment to 3 days from now.", "reschedule", {"date": "2025-05-04"}),
    ("Book the cabin from the 5th to the 9th of May.", "book_cabin", {"check_in": "2025-05-05", "check_out": "2025-05-09"}),
    ("I need a rental car, 5 to 9 May.", "rent_car", {"pickup": "2025-05-05", "dropoff": "2025-05-09"}),
    ("Send me my statement for March.", "email_statement", {"month": "2025-03"}),
    ("Book a table for 4 on May 20 at 7pm.", "book_table", {"date": "2025-05-20", "time": "19:00", "party_size": 4}),
    ("Book a table for 4 on May 20 at 7:30 PM.", "book_table", {"date": "2025-05-20", "time": "19:30", "party_size": 4}),
]
for user, tool, args in cases:
    m = RunMonitor(system=SYS)
    m.user(user)
    dec = m.before_call(tool, args)
    print(f"{user:48} actual={dec.action:5} expected=allow  {dec.reason()}")
