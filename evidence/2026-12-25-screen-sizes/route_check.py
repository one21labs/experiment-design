"""Does each route at the size `choose` names really find every change that helps and prove it in 80 % of tests? Answer by answer,
with screen.py's own dealing and compare.py's exact p; the sizes come from formulas, so this is an independent check."""
import random
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import compare as c
import screen as s

TESTS = 250


def one(job):
    k, route, label = job
    w = s.World(k, 0.15, 0.3, 0.5)
    size = s.routes_for_changes(w)[route][label]
    useful = {"few": 1, "half": max(1, round(k / 2)), "most": k}[label]
    rng, won, found, rider = random.Random(9), 0, 0, 0

    def item():
        ease, taste = rng.gauss(0, 1), [rng.gauss(0, 1) for _ in range(k)]
        return lambda on: ease + w.noise * (sum(taste[j] for j in on) + rng.gauss(0, 1)) + w.lift * sum(j < useful for j in on) > w.line

    def p_of(v):
        return c.sign_flip_p([[x] for x in v], 1), sum(v)
    for t in range(TESTS):
        diffs = [[] for _ in range(k)]
        if route == "combined":
            for x in s.deal([{"item": i, "group": i} for i in range(size["first"])], k, t):
                a = item()
                g = [a([j for j in range(k) if m[j] == "1"]) for m in x["mixes"]]
                for j in range(k):
                    diffs[j].append((g[0] - g[1]) * (1 if x["mixes"][0][j] == "1" else -1))
        else:
            for _ in range(size["first"]):
                a = item()
                base = a([])
                for j in range(k):
                    diffs[j].append(a([j]) - base)
        on = [j for j, v in enumerate(diffs) if p_of(v)[0] < 0.20 and sum(v) > 0]
        all_found = all(j in on for j in range(useful))
        found += all_found
        rider += any(j >= useful for j in on)
        if all_found:
            v = []
            for _ in range(size["final"]):
                a = item()
                v.append(a(on) - a([]))
            p, total = p_of(v)
            won += p < 0.05 and total > 0
    return f"{k} changes, {label:4} help, {route:13}: {size['answers']:4} answers ({size['first']}+{size['final']}); found all {found / TESTS:.0%}, found and proved {won / TESTS:.0%}, a passenger in {rider / TESTS:.0%}"


if __name__ == "__main__":
    with Pool(8) as pool:
        for line in pool.imap(one, [(k, r, h) for k in (3, 6) for h in s.HELPFUL for r in ("one at a time", "combined")]):
            print(line)
