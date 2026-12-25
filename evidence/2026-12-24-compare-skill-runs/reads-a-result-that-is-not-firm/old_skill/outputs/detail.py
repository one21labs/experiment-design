"""Judge habits, the exact number of doubtful grades that decides, and the list a person grades.
Usage: python -B detail.py <compare.py folder> <work folder>"""
import json, sys, random
from collections import Counter, defaultdict

sys.path.insert(0, sys.argv[1])
import compare as c

w = sys.argv[2]
d = json.load(open(f"{w}/design.json", encoding="utf-8"))
rows = c.lines(f"{w}/grades.jsonl")
t, group = c.table(d, rows)
for key, n in sorted(Counter((r["judge"], r["version"], r["grade"]) for r in rows).items()):
    print(*key, n)

doubt = [i for i in group if t["new"][i][2]]
per = defaultdict(list)
for i in doubt:
    per[group[i]].append(i)
print("doubtful per group:", sorted(map(len, per.values()), reverse=True))


def verdict_with(against):
    new = dict(t["new"])
    for i in against:
        new[i] = (0.0, float("wrong" in sys.argv), new[i][2])
    return c.verdict(d, d["comparisons"][0], t["old"], new, group, 0.05)


# Fewest rulings of "partly" that lose the verdict: tried with random picks and with picks packed into few groups.
rng = random.Random(2)
for k in range(1, len(doubt) + 1):
    picks = [rng.sample(doubt, k) for _ in range(3000)]
    packed = [i for g in sorted(per, key=lambda g: -len(per[g])) for i in per[g]][:k]
    lost = [verdict_with(p)["verdict"] != "BETTER" for p in picks + [packed]]
    if any(lost):
        print(f"first k that can lose the verdict: {k} ({sum(lost)}/{len(lost)} tries)")
        break
for k in range(k, len(doubt) + 1):
    if all(verdict_with(rng.sample(doubt, k))["verdict"] != "BETTER" for _ in range(3000)):
        print(f"k at which it is lost in all random picks: {k}")
        break
r = verdict_with(doubt[:12])
print(f"example, 12 of 24 ruled partly: {r['verdict']} {r['difference']:+.1%} [{r['low']:+.1%},{r['high']:+.1%}] p {r['p']:.3f}")

rest = sorted((i, v) for v in ("old", "new") for i in group if not t[v][i][2])
extra = random.Random(1).sample(rest, 5)
sheet = [(i, "new") for i in doubt] + extra
random.Random(3).shuffle(sheet)
print("sheet:", sheet)
