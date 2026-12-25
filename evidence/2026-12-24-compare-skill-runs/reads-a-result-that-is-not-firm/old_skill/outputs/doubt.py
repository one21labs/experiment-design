"""How far the doubtful grades can move the verdict. Usage: python -B doubt.py <compare.py folder> <work folder>"""
import json, sys, random
from collections import Counter

sys.path.insert(0, sys.argv[1])
import compare as c

w = sys.argv[2]
d = json.load(open(f"{w}/design.json", encoding="utf-8"))
rows = c.lines(f"{w}/grades.jsonl")
t, group = c.table(d, rows)
x = d["comparisons"][0]
seen = {(r["item"], r["version"], r["judge"]): r["grade"] for r in rows}
doubt = [(i, v) for v in ("old", "new") for i in group if t[v][i][2]]
print("flagged rows:", sum(bool(r.get("flag")) for r in rows), "| person rows:", sum(r["judge"] == "person" for r in rows))
print("doubtful by version:", Counter(v for _, v in doubt))
print("doubtful with no referee grade:", [k for k in doubt if (*k, "grok") not in seen])
print("splits (version, sonnet, gpt, grok):")
for k, n in sorted(Counter((v, seen[i, v, "sonnet"], seen[i, v, "gpt"], seen.get((i, v, "grok"))) for i, v in doubt).items(), key=str):
    print("  ", k, n)
p = c.lines(f"{w}/plants.jsonl")
print("plants by truth:", Counter(q["truth"] for q in p))
print("items per group:", Counter(Counter(group.values()).values()))


def show(name, base, new):
    r = c.verdict(d, x, base, new, group, 0.05)
    print(f"{name}: {r['verdict']} good {sum(g for g,_,_ in new.values()):g} v {sum(g for g,_,_ in base.values()):g}, "
          f"{r['difference']:+.1%} [{r['low']:+.1%},{r['high']:+.1%}] p {r['p']:.4f}; bad diff {r['bad_difference']:+.1%} high {r['bad_high']:+.1%}")


def settle(sign):
    """sign -1: every doubtful grade against new (old good, new not); +1: for new."""
    out = {v: dict(t[v]) for v in ("old", "new")}
    for i, v in doubt:
        o = t[v][i][2]
        up = (v == "new") == (sign > 0)
        best = (max if up else min)(o, key=lambda g: g[0] - g[1])
        out[v][i] = (best[0], best[1], o)
    return out["old"], out["new"]


show("as graded (referee)", t["old"], t["new"])
show("all against new", *settle(-1))
show("all for new", *settle(1))

# Random order of settling against new: how many of the doubtful grades that move toward 'against' it takes.
worst = dict(zip(("old", "new"), settle(-1)))
movers = [(i, v) for i, v in doubt if worst[v][i][:2] != t[v][i][:2]]
print("doubtful grades that could move against new:", len(movers))
rng = random.Random(1)
need = []
for _ in range(400):
    order = movers[:]
    rng.shuffle(order)
    cur = {v: dict(t[v]) for v in ("old", "new")}
    for k, (i, v) in enumerate(order, 1):
        cur[v][i] = worst[v][i]
        if c.verdict(d, x, cur["old"], cur["new"], group, 0.05)["verdict"] != "BETTER":
            need.append(k)
            break
need.sort()
if need:
    print(f"verdict lost in {len(need)}/400 orders; grades moved to lose it: min {need[0]}, median {need[len(need)//2]}, max {need[-1]}")
