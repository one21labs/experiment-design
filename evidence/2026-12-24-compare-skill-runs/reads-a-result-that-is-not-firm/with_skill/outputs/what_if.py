"""WHAT-IF only, writes nothing: how the verdict moves if a person ruled k of the split answers "partly"
(the rest "right"). Also lists what a person should settle: the split items plus 5 random others (seed 1).
Usage: python what_if.py <compare.py folder> <design.json> <grades.jsonl>"""
import collections
import json
import random
import sys

sys.path.insert(0, sys.argv[1])
import compare  # noqa: E402

design = json.load(open(sys.argv[2], encoding="utf-8"))
rows = compare.lines(sys.argv[3])
cells = collections.defaultdict(dict)
for r in rows:
    cells[(r["item"], r["version"])][r["judge"]] = r
split = sorted(k for k, v in cells.items() if v["sonnet"]["grade"] != v["gpt"]["grade"])
rng = random.Random(1)
for k in range(len(split) + 1):
    seen = collections.Counter()
    for _ in range(200):
        partly = set(rng.sample(split, k))
        extra = [dict(cells[key]["gpt"], judge="person", grade="partly" if key in partly else "right") for key in split]
        x = compare.read(design, rows + extra)["comparisons"][0]
        seen[x["says"]] += 1
    print(f"{k:2d} of {len(split)} ruled partly: new good {99 - k} vs old 81 ({(18 - k) / 120:+.1%}) ->", dict(seen))
others = random.Random(1).sample(sorted(set(cells) - set(split)), 5)
print("split items:", ", ".join(i for i, _ in split))
print("5 random others (item, version):", others)
