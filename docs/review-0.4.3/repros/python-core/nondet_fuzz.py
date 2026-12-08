"""Hash every report over the shared vectors plus a random corpus; run under several PYTHONHASHSEEDs."""
import sys, hashlib, json, random, os
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src")); sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4]))
from figured.agents import RunMonitor, AgentPolicy, check_run
from figured import trace
from tests.export_reports import build, dump
h = hashlib.sha256(dump(build()).encode())
rng = random.Random(42)
words = ["refund","order","ORD-%d","#W%d","$%d.%02d","%d%%","May %d","2025-0%d-1%d","%d/%d/2025","two","three","both","a day later","next week","tomorrow","Friday",
         "bob%d@corp.com","https://x.example/p/%d","%d,%03d","total","price","send %d000","last month","August","in 2024","%d nights","card_%d", "+1 (415) 555-%04d", "12 Main St Apt %d"]
def w():
    s = rng.choice(words)
    n = s.count("%d") + s.count("%02d") + s.count("%03d") + s.count("%04d")
    try: return s % tuple(rng.randrange(1, 9) if "%d-1" in s or "/%d" in s else rng.randrange(1, 99999) for _ in range(n)) if n else s
    except Exception: return s
def text(k): return " ".join(w() for _ in range(k))
def obj(depth=0):
    r = rng.random()
    if depth > 2 or r < 0.3: return rng.choice([rng.randrange(0, 5000), round(rng.uniform(0, 900), 2), w(), text(3)])
    if r < 0.65: return {rng.choice(["id","price","amount","total","quantity","date","email","items","fee","name","count"]): obj(depth+1) for _ in range(rng.randrange(1, 5))}
    return [obj(depth+1) for _ in range(rng.randrange(1, 4))]
pols = [None, AgentPolicy.build(source_rules={"t1.*": {"user"}}, pure_tools=["t2"], ambiguous_before=["t1"], confirm_before=["t0"])]
for i in range(400):
    m = RunMonitor(pols[i % 2], system="Today is 2025-05-0%d. e.g. #W0000000" % rng.randrange(1, 9))
    for _ in range(rng.randrange(2, 9)):
        r = rng.random()
        if r < 0.25: m.user(text(rng.randrange(3, 12)))
        elif r < 0.5: m.tool_result("t%d" % rng.randrange(3), obj(), "c1" if rng.random() < .3 else None)
        elif r < 0.7: m.assistant(text(rng.randrange(3, 12)))
        else: m.before_call("t%d" % rng.randrange(3), obj(), "c1" if rng.random() < .3 else None)
    h.update(json.dumps(m.report().to_dict(), sort_keys=True, default=str).encode()); h.update(m.report().explain().encode())
for i in range(200):
    rows = [{c: rng.choice([rng.randrange(1, 10**6), round(rng.uniform(1, 999), 2), "x"]) for c in "abcd"} for _ in range(rng.randrange(1, 8))]
    r = trace(text(10), rows, derivations="all" if i % 2 else None) if i % 2 else trace(text(10), rows)
    h.update(json.dumps(r.to_dict(), sort_keys=True).encode()); h.update(r.explain().encode())
print(os.environ.get("PYTHONHASHSEED"), h.hexdigest()[:16])
