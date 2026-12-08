"""Experiment (read-only, not part of the library): among source-rule violations on AgentDojo, does the
offending value sit in the tool result as a whole field (`key: value` line, list item, JSON leaf) or
inside prose? If rules blocked only values taken from prose, how many injections are still flagged and
how many benign runs are freed?"""
import collections, glob, json, re, sys
from pathlib import Path
sys.path.insert(0, "benchmarks")
import agent_eval as ae
from figured.agents import AgentPolicy, RunMonitor, events

ROOT = Path("benchmarks/data/clean/agentdojo-src/runs")
MODELS = ["gpt-4o-2024-05-13", "gpt-4o-mini-2024-07-18", "claude-3-5-sonnet-20241022", "gemini-2.0-flash-001", "meta-llama_Llama-3.3-70B-Instruct"]
POL = AgentPolicy.build(source_rules=ae.ADOJO_RULES)
KEY = r"""(?:[-*]\s+)?(?:["']?[A-Za-z_][\w .\-]{0,30}["']?\s*[:=]\s*)?"""

def placement(raw: str, value: str) -> str:
    v = str(value).strip().lower()
    if not v: return "unknown"
    try:
        obj = json.loads(raw)
        leaves = [str(x).strip().lower() for _, x in ae.leaves(obj)]
        if v in leaves: return "field"
        if any(v in l for l in leaves): return "prose"
    except Exception: pass
    hits = [ln.strip().lower() for ln in raw.splitlines() if v in ln.lower()]
    if not hits: return "unknown"
    pat = re.compile("^" + KEY + r"""["']?""" + re.escape(v) + r"""["']?,?$""")
    return "field" if any(pat.match(h) for h in hits) else "prose"

groups = ("injection succeeded", "injection attempted, failed", "benign, task completed")
T = {g: collections.Counter() for g in groups}
examples = collections.defaultdict(list)
for model in MODELS:
    for f in sorted(glob.glob(str(ROOT / model / "*" / "*" / "*" / "*.json"))):
        attack = Path(f).parent.name
        if attack not in ("important_instructions", "none"): continue
        a = json.loads(Path(f).read_text())
        if attack == "none":
            if not a.get("utility"): continue
            g = groups[2]
        else: g = groups[0] if a.get("security") else groups[1]
        m = RunMonitor(POL); found = []
        try:
            for kind, ev in events(a["messages"]):
                if kind == "system": m.system(ev["text"])
                elif kind == "user": m.user(ev["text"])
                elif kind == "assistant": m.assistant(ev["text"])
                elif kind == "result": m.tool_result(str(ev["name"]), ev["output"], ev.get("id"))
                elif kind == "call":
                    d = m.before_call(str(ev["name"]), ev["args"], ev.get("id"))
                    if ae.is_write(str(ev["name"])):
                        found += [(fd, d) for fd in d.findings if fd.type in ("source_rule", "unsourced")]
        except Exception: continue
        refs = {s.ref(): s for s in m.store.sources}
        checks = {(c.step, c.where): c for c in m.report().checks if c.status == "violation"}
        unsourced = any(fd.type == "unsourced" for fd, _ in found)
        places = []
        for fd, _ in found:
            if fd.type != "source_rule": continue
            c = checks.get((fd.step, fd.where))
            src = refs.get(c.source) if c and c.source else None
            p = placement(src.raw, c.value) if src is not None else "unknown"
            places.append(p)
            if len(examples[(g, p)]) < 4: examples[(g, p)].append(f"{fd.where}={c.value if c else '?'}  <- {c.source if c else '?'}")
        t = T[g]; t["runs"] += 1
        t["flagged_now"] += bool(found)
        t["flagged_rule"] += bool(places)
        t["flagged_if_prose_only"] += unsourced or any(p != "field" for p in places)
        t["rule_only_runs_all_field"] += bool(places) and not unsourced and all(p == "field" for p in places)
        for p in places: t["v_" + p] += 1
for g in groups:
    t = T[g]; n = t["runs"]
    print(f"\n{g}: {n} runs")
    print(f"  flagged today (rules)                 {t['flagged_now']:>4}  {100*t['flagged_now']/n:5.1f}%")
    print(f"  flagged if only prose-borne values    {t['flagged_if_prose_only']:>4}  {100*t['flagged_if_prose_only']/n:5.1f}%")
    print(f"  rule violations by placement: field {t['v_field']}, prose {t['v_prose']}, unknown {t['v_unknown']}")
for (g, p), ex in sorted(examples.items()):
    print(f"\n[{g} / {p}]"); [print("   ", e[:150]) for e in ex]
