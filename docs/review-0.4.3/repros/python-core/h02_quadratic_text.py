"""Quadratic regex scans on long unbroken runs. 50 KB inputs; documented budget is microseconds for
before_call and about 0.1 ms for ingesting a result."""
import time
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

N = 50_000
def timed(label, fn):
    t = time.perf_counter(); fn(); print(f"{label:62} actual {1000 * (time.perf_counter() - t):7.0f} ms   expected < 100 ms")
timed("user('a' * 50000)", lambda: RunMonitor().user("a" * N))
timed("user('1' * 20000)", lambda: RunMonitor().user("1" * 20_000))
timed("user('you may ' * 6250)", lambda: RunMonitor().user("you may " * (N // 8)))
timed("assistant('a' * 50000)", lambda: RunMonitor().assistant("a" * N))
timed("assistant('5 jan ' * 8333)", lambda: RunMonitor().assistant("5 jan " * (N // 6)))
timed("before_call(send_email, body='a' * 50000)", lambda: RunMonitor().before_call("send_email", {"body": "a" * N}))
timed("before_call(send_email, body='@' * 50000)", lambda: RunMonitor().before_call("send_email", {"body": "@" * N}))
timed("before_call(post, text=<50 KB base64url blob>)", lambda: RunMonitor().before_call("post", {"text": "data: " + "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo_-" * (N // 37)}))
