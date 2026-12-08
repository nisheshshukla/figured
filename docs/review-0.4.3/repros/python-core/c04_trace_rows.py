"""trace() raises on a list of JSON objects with one null or non-object element ('an API or tool
response' is a documented input), and on a Fraction cell too large for a float."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from fractions import Fraction
from figured import trace
for rows in ([{"a": 3000}, None], [{"a": 3000}, [2, 3]], [[3000, 2], 3], [{"a": Fraction(10**400), "b": 3000}]):
    try:
        print(str(rows)[:40].ljust(42), "actual: ok =", trace("Total 3,000", rows).ok, " expected: ok = True")
    except Exception as e:
        print(str(rows)[:40].ljust(42), "actual: RAISED", type(e).__name__, str(e)[:50], " expected: ok = True")
