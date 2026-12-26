#!/usr/bin/env python3
"""Does one version reach a fixed mark, such as 90 % right? For two versions use compare.py.

  python mark.py plan design.json                                    the chance of showing it, and the items it takes
  python mark.py read design.json grades.jsonl [--plants P G]        REACHES THE MARK, MISSES THE MARK or NOT SHOWN

The score of a sample is not the score of the version: 92 of 100 right is compatible with 85 %. So the verdict is read from
the limits, not from the score. They are the exact binomial limits on the items' real worth, which is less than their number when items
share a source (Korn and Graubard 1998). Forms: skills/compare/references/files.md. Python 3.9+, git, no packages, no model calls.
"""
import argparse, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c  # noqa: E402
from compare import Stop, gates  # noqa: E402

P = 0.05        # both ends together: 2.5 % of versions exactly at the mark are said to reach it
POWER = 0.80


def worth(n, g, alike):
    """How many unrelated items n items of g groups are worth."""
    return n / (1 + max(0.0, n / g - 1) * alike)


def exact(share, size):
    """The exact limits for a share seen on `size` unrelated items, rounded to the safe side."""
    size = max(1, math.floor(size + 1e-9))
    bad, good = (math.ceil(x * size - 1e-9) for x in (1 - share, share))
    return 1 - c.rare_upper(bad, size, P / 2), c.rare_upper(good, size, P / 2)


def limits(groups):
    """(share, low, high) of good answers. groups: a list of lists of 0..1, one list for each source."""
    n, g = sum(map(len, groups)), len(groups)
    share = sum(map(sum, groups)) / n
    if g < 2:
        return share, 0.0, 1.0
    size = worth(n, g, c.ALIKE[-1])  # nothing varies: no spread to learn from, so items are taken to be much alike
    spread = g / (g - 1) * sum((sum(v) - share * len(v)) ** 2 for v in groups) / n ** 2
    if 0 < share < 1 and spread:
        size = min(n, share * (1 - share) / spread * (c.t_value(P, max(1, n - 1)) / c.t_value(P, g - 1)) ** 2 + 1)  # +1: n itself when unrelated
    return (share, *exact(share, size))


def verdict(groups, mark):
    share, low, high = limits(groups)
    word = "REACHES THE MARK" if low >= mark else "MISSES THE MARK" if high < mark else "NOT SHOWN"
    return {"share": share, "low": low, "high": high, "verdict": word}


def chance(n, g, mark, rate, alike):
    """Chance that a version truly right at `rate` is shown to reach the mark."""
    size = max(1, math.floor(worth(n, g, alike)))
    total = 0.0
    for bad in range(size + 1):
        if 1 - c.rare_upper(bad, size, P / 2) < mark:
            break
        total += math.exp(math.lgamma(size + 1) - math.lgamma(bad + 1) - math.lgamma(size - bad + 1)
                          + bad * math.log(1 - rate) + (size - bad) * math.log(rate))
    return total


def items_needed(mark, rate, per_group=1.0, alike=0.0):
    """Fewest items (in steps of 5 %) with an 80 % chance; None above 20,000."""
    n = 10
    while n <= 20000:
        if chance(n, n / per_group, mark, rate, alike) >= POWER:
            return n
        n = math.ceil(n * 1.05)
    return None


def as_comparison(d):
    """The design as compare.py knows one, for its checks of grades and judges."""
    return {"differ": 0.3, "smallest_useful": 0.1, **d, "looks": [{"items": d["items"], "p": P}],
            "comparisons": [{"name": "mark", "base": d["version"], "new": d["version"], "claim": "better", "if_shown": d["if_reached"],
                             "if_not_shown": d["if_not"]}]}


def check(d):
    lost = [k for k in ("version", "mark", "expected", "items", "if_reached", "if_not") if not d.get(k)]
    if lost:
        raise Stop(f"The design has no {', '.join(lost)}. A test against a mark needs them (skills/compare/references/files.md).")
    for k in ("mark", "expected"):
        if not isinstance(d[k], (int, float)) or isinstance(d[k], bool) or not 0 < d[k] < 1:
            raise Stop(f"{k} is {d[k]}. It is a share between 0 and 1: 0.9 for 90 %.")
    if d["expected"] <= d["mark"]:
        raise Stop(f"expected is {d['expected']} and the mark {d['mark']}. No test can show that a version reaches a mark that it is not truly above. "
                   "Improve the version first, or say what lower mark would still do.")
    c.check(as_comparison(d))
    if not 12 <= d["groups"] <= d["items"]:
        raise Stop(f"groups is {d['groups']} for {d['items']} items. Use at least 12 different sources (30 or more is sound), and at most one for each item.")


def show_plan(a):
    d = load(a.design)
    check(d)
    judges = len(set(d["judges"]) - c.EXEMPT)
    minutes = d["items"] * d["seconds_per_answer"] / 60 if d.get("seconds_per_answer") else None
    g = gates.check(d, d["items"], (d["items"] + c.PLANTED) * judges if judges else 0, minutes)
    n, size, mark, rate = d["items"], d["items"] / d["groups"], d["mark"], d["expected"]
    alone, alike = (chance(n, d["groups"], mark, rate, x) for x in c.ALIKE)
    print(f"{n} items from {d['groups']} sources, mark {mark:.0%}. If the version is truly {rate:.1%} right, the chance to show that it reaches the mark:\n"
          f"  {alone:.0%} when items of one source are unrelated, {alike:.0%} when they are much alike")
    need = [items_needed(mark, rate, size, x) for x in c.ALIKE]
    print("For an 80 % chance: " + " or ".join(f"{x:,} items" if x else "more than 20,000 items" for x in need) + " (unrelated, much alike).")
    sure = next((r / 1000 for r in range(math.ceil(mark * 1000) + 1, 1000) if chance(n, d["groups"], mark, r / 1000, 0.0) >= POWER), None)
    print(f"With {n} items a version must truly be {sure:.1%} right to have that chance." if sure else f"With {n} items no version has that chance.")
    print(gates.sum_line(g))
    for note in g["notes"]:
        print("Note:", note)
    faults = list(g["refused"])
    if alone < POWER:
        faults.append(f"Too small: take {need[0]:,} items or more, or accept that NOT SHOWN is the likely outcome and do not run it." if need[0] else
                      "Too small at any size: the version is expected to be too close to the mark. Improve it first, or set another mark with a reason.")
    if faults:
        print("NOT READY: these come before the run, in this order:\n" + "\n".join("  " + x for x in faults))
        return 1
    print("READY. Next: commit the design, run every item once, grade, then mark.py read.")
    return 0


def read(a):
    d, rows = load(a.design), c.lines(a.grades)
    check(d)
    plan = as_comparison(d)
    plants, marks = map(c.lines, a.plants) if a.plants else (None, None)
    faults = c.not_frozen(a.design, a.grades) + c.off_plan(plan, rows, 1) + c.unchecked_judges(plan, rows, plants, marks)
    if faults and not a.trial:
        raise Stop("this reading cannot stand as a result:\n" + "\n".join(f"  - {x}" for x in faults) + "\nPut these right and read again. To see the "
                   "numbers meanwhile, add --trial.")
    grades, group = c.table(plan, rows)
    grades = grades[d["version"]]

    def judged(pick):
        per = {}
        for i, (good, _, doubt) in grades.items():
            per.setdefault(group[i], []).append(pick([o[0] for o in doubt]) if doubt and pick else good)
        return verdict(list(per.values()), d["mark"])
    v = judged(None)
    firm = judged(min)["verdict"] == judged(max)["verdict"] == v["verdict"]
    if a.trial:
        print("TRIAL ONLY, not a result. Do not report or act on what follows.")
    print(f"{v['verdict']}{'' if firm else ', NOT FIRM'}: {v['share']:.1%} right on {len(grades)} items from {len(set(group.values()))} sources "
          f"[{v['low']:.1%} to {v['high']:.1%}], mark {d['mark']:.0%}.")
    if not firm:
        doubt = [i for i, x in grades.items() if x[2]]
        print(f"NOT FIRM: {len(doubt)} doubtful grades could change this (first: {', '.join(map(str, doubt[:5]))}). A person settles them, blind, before "
              "anything is done on it.")
    elif v["verdict"] == "REACHES THE MARK":
        print(f"Next, as the design says: {d['if_reached']}")
    elif v["verdict"] == "MISSES THE MARK":
        print(f"Next, as the design says: {d['if_not']}")
    else:
        print(f"It may be above the mark or below it: this is not the same as missing it. As the design says: {d['if_not']}")
    return 1 if a.trial else 0


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("plan").add_argument("design")
    r = sub.add_parser("read")
    r.add_argument("design")
    r.add_argument("grades")
    r.add_argument("--plants", nargs=2, metavar=("PLANTS", "PLANT_GRADES"))
    r.add_argument("--trial", action="store_true", help="show the numbers although the design is not frozen or the judges are not checked")
    a = ap.parse_args(argv)
    try:
        return show_plan(a) if a.what == "plan" else read(a)
    except Stop as e:
        print(f"mark: {e}", file=sys.stderr)
    except FileNotFoundError as e:
        print(f"mark: {e.filename} is not there. Check the path and run again.", file=sys.stderr)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"mark: a field is missing or a file has the wrong form ({type(e).__name__}: {e}). Compare your files with "
              "skills/compare/references/files.md, then run again.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
