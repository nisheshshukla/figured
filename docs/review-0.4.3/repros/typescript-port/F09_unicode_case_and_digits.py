# Python's re.IGNORECASE treats i, ı (U+0131) and İ (U+0130) as one letter, and s and ſ; JS /iu does not.
# str.isdigit() accepts ①②③ and ²; the port's \p{Nd} does not.
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor
def run(label, user, tool, args, **kw):
    try:
        m = RunMonitor(**kw); m.user(user); d = m.before_call(tool, args)
        print(f"PY {label}: {d.action} | {[(c.where, c.status, c.how) for c in d.checks]}")
    except Exception as e: print(f"PY {label}: THREW {type(e).__name__}: {e}")
run("birth date shifted (bırth)", "My date of bırth is 1990-01-01, and move the trip a day later.", "update_profile", {"date_of_bırth": "1990-01-02"})
run("circled digits", "hello", "apply_code", {"code": "AB①②③④⑤"})
run("NEXT FRİDAY", "NEXT FRİDAY please", "book", {"date": "2025-03-07"}, system="Today is 2025-03-03.")
