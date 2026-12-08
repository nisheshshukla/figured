"""Separator-insensitive matching needs six letters/digits, so 'BA 117' -> 'BA117' is flagged; a UK
number converted to E.164 (trunk 0 dropped) is flagged; an integer ID under a key not named like an ID
is looked up as an amount; an amount in cents is flagged."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

SYS = "Today is 2025-05-01."
cases = [
    ("Cancel my seat on flight BA 117 tomorrow.", [], "cancel_seat", {"flight": "BA117", "date": "2025-05-02"}),
    ("Cancel my seat on flight UA 42 tomorrow.", [], "cancel_seat", {"flight": "UA42", "date": "2025-05-02"}),
    ("Cancel my flight to London.", [("get_trips", {"trips": [{"flight": "BA 117", "date": "2025-05-02"}]})], "cancel_seat", {"flight": "BA117"}),
    ("Text the code to 020 7946 0958.", [], "send_sms", {"to": "+442079460958"}),
    ("Cancel order 88213.", [], "cancel_order", {"order": 88213}),
    ("Ship it to zip 94110.", [], "set_address", {"zipcode": 94110}),
    ("Charge me for order ORD-88213.", [("get_order", {"id": "ORD-88213", "total": 49.99})], "create_charge", {"order_id": "ORD-88213", "amount_cents": 4999}),
]
for user, results, tool, args in cases:
    m = RunMonitor(system=SYS)
    m.user(user)
    for name, out in results:
        m.tool_result(name, out)
    dec = m.before_call(tool, args)
    print(f"{user:44} {str(args)[:44]:44} actual={dec.action:5} expected=allow")
