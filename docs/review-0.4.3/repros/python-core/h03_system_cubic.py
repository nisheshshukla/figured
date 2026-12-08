r"""The as-of reader (_AS_OF) has three adjacent \s* after 'today' / 'the date' / 'current date': cubic
backtracking when blank lines follow and fewer than six characters come before the next line break."""
import time
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, check_run

for n in (200, 400, 800):
    t = time.perf_counter()
    RunMonitor().system("Policy: orders can be cancelled today" + "\n" * n + "END")
    print(f"system prompt, 'today' + {n} blank lines ({n + 40} chars): actual {1000 * (time.perf_counter() - t):6.0f} ms   expected ~1 ms")
t = time.perf_counter()
check_run([{"role": "system", "content": "the date" + "\n" * 600 + "x"}, {"role": "user", "content": "hi"}])
print(f"check_run, system message 'the date' + 600 blank lines: actual {1000 * (time.perf_counter() - t):6.0f} ms   expected ~1 ms")
