#!/usr/bin/env python3
"""/compare: plan and read a test that compares versions of anything over the same items. Stdlib only, no model calls.

  compare.py plan   design.json                               is the test fit to settle its question? chances and time
  compare.py judges design.json plants.jsonl grades.jsonl     did each judge catch the planted faults?
  compare.py read   design.json grades.jsonl [--look N]       the verdicts, how sure they are, what a person must check

design.json and the line formats: skills/compare/references/files.md. Every item is answered by every version, so versions
are compared item by item. Items that belong together (questions on one document, tasks from one repo) form a group, and
the group is what counts: the interval is cluster-robust with t on groups - 1, p is an exact sign-flip test over groups.
"""
import argparse, json, math, os, random, sys
from collections import Counter, defaultdict
from statistics import NormalDist

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from benchstats import t95  # noqa: E402

FALSE_ALARMS = 0.065  # 5 % plus the noise of the simulation
ALIKE = (0.0, 0.15)   # share of the spread that belongs to the group: none, and a common high value


class Stop(Exception):
    """Cannot go on; the message says why and what to do."""


# --- statistics ---------------------------------------------------------------------------------------------------------

def interval(groups):
    """Mean difference per item with a 95 % interval. groups: a list of lists of item differences.

    Never narrower than what seeing no difference at all would prove (1 - 0.025^(1/items)): a handful of differing items
    gives a tiny standard error that says nothing about rare events."""
    n, g = sum(map(len, groups)), len(groups)
    mean = sum(map(sum, groups)) / n
    if g < 2:
        return mean, -1.0, 1.0
    spread = sum((sum(v) - mean * len(v)) ** 2 for v in groups)
    half = max(t95(g - 1) * math.sqrt(g / (g - 1) * spread) / n, 1 - 0.025 ** (1 / n))
    return mean, max(-1.0, mean - half), min(1.0, mean + half)


def sign_flip_p(groups, scale):
    """Exact two-sided p: how often random signs on the group totals give a sum at least this far from zero."""
    sums = [round(sum(v) * scale) for v in groups]
    seen, ways = abs(sum(sums)), {0: 1}
    for s in filter(None, sums):
        new = defaultdict(int)
        for total, count in ways.items():
            new[total + s] += count
            new[total - s] += count
        ways = new
    return sum(n for total, n in ways.items() if abs(total) >= seen) / sum(ways.values())


def holm(ps):
    out, worst = [0.0] * len(ps), 0.0
    for k, i in enumerate(sorted(range(len(ps)), key=ps.__getitem__)):
        worst = max(worst, min(1.0, (len(ps) - k) * ps[i]))
        out[i] = worst
    return out


# --- design ---------------------------------------------------------------------------------------------------------------

def check(d):
    lost = [k for k in ("question", "good", "grades", "judges", "comparisons", "looks", "groups", "differ", "smallest_useful", "sets")
            if not d.get(k)]
    if lost:
        raise Stop(f"The design has no {', '.join(lost)}. Fill these in (skills/compare/references/files.md) and run plan again.")
    unknown = set(d["good"] + d.get("bad", [])) - set(d["grades"])
    if unknown:
        raise Stop(f"good and bad name grades that are not in grades: {sorted(unknown)}. Make the lists agree.")
    if d["sets"].get("tuning") and d["sets"]["tuning"] == d["sets"].get("held_out"):
        raise Stop("The tuning set and the held-out set are the same. A version chosen on a set scores too high on it: "
                   "collect new items, from other groups, for the final test.")
    for x in d["comparisons"]:
        name = x.get("name", "a comparison")
        lost = [k for k in ("name", "base", "new", "claim", "if_shown", "if_not_shown") if not x.get(k)]
        if lost:
            raise Stop(f"{name} has no {', '.join(lost)}. Say what each outcome leads to before the run.")
        if x["if_shown"].strip() == x["if_not_shown"].strip():
            raise Stop(f"{name} leads to the same action either way ({x['if_shown']}), so it is not worth running. Leave it out.")
        if x["claim"] not in ("better", "no worse"):
            raise Stop(f"{name}: claim is '{x['claim']}'. Use 'better' or 'no worse'.")
        if x["claim"] == "no worse" and not x.get("margin"):
            raise Stop(f"{name} claims 'no worse' without a margin. Set margin to the largest loss you would accept (0.05 = 5 "
                       "points), now and not after the grades are in.")


def simulate(d, gain, alike, runs, rng):
    """How often each look sees `gain`: returns (share found by any look, share found at the first look, z values at the end)."""
    items, groups, differ = d["looks"][-1]["items"], d["groups"], d["differ"]
    limits = [(look["items"], NormalDist().inv_cdf(1 - look["p"] / 2)) for look in d["looks"]]
    sd = math.sqrt(alike * max(differ - gain ** 2, 0))
    any_look = first = 0
    for _ in range(runs):
        shift = [min(differ, max(-differ, gain + rng.gauss(0, sd))) if sd else gain for _ in range(groups)]
        order = [i % groups for i in range(items)]
        rng.shuffle(order)
        sums, done = [0] * groups, 0
        for look, (n, z) in enumerate(limits):
            for g in order[done:n]:
                u = rng.random()
                sums[g] += (u < (differ + shift[g]) / 2) - (u > 1 - (differ - shift[g]) / 2)
            done = n
            square = sum(s * s for s in sums)
            if square and abs(sum(sums)) / math.sqrt(square) > z:
                any_look += 1
                first += look == 0
                break
    return any_look / runs, first / runs


def passes_if_equal(d, margin, alike):
    """Chance that 'no worse' is shown when the two versions are truly equal (normal approximation)."""
    n = d["looks"][-1]["items"]
    crowd = 1 + (max(n / d["groups"], 1) - 1) * alike
    room = margin / math.sqrt(d["differ"] * crowd / n) - 1.96
    return NormalDist().cdf(room)


def plan(d, runs=4000):
    check(d)
    rng = random.Random(1)
    false_alarms = simulate(d, 0.0, ALIKE[0], runs, rng)[0]
    if false_alarms > FALSE_ALARMS:
        raise Stop(f"With these looks {false_alarms:.0%} false alarms are to be expected when nothing changed, not 5 %. Looking more than once "
                   "needs stricter limits: for example p 0.02 at 100 items and 0.042 at 160, or one look with p 0.05.")
    useful = d["smallest_useful"]
    chances = []
    for alike in ALIKE:
        for gain in (useful * f for f in (0.67, 1.0, 1.33)):
            if gain <= d["differ"]:
                found, first = simulate(d, gain, alike, runs, rng)
                chances.append({"gain": gain, "alike": alike, "found": found, "at_first_look": first})
    at_useful = {x["alike"]: x["found"] for x in chances if x["gain"] == useful}
    seconds = sum(d.get("seconds", {}).values())
    return {"false_alarms": false_alarms, "chances": chances, "large_enough": at_useful.get(ALIKE[0], 0) >= 0.8,
            "safe": at_useful.get(ALIKE[1], 0) >= 0.8,
            "no_worse": [{"name": x["name"], "alike": a, "passes_if_equal": passes_if_equal(d, x["margin"], a)}
                         for x in d["comparisons"] if x["claim"] == "no worse" for a in ALIKE],
            "minutes": [round(look["items"] * seconds / 60) for look in d["looks"]] if seconds else None}


# --- judges ---------------------------------------------------------------------------------------------------------------

def judge_check(d, plants, marks):
    allowed, out = d.get("plants_allowed", 3), {}
    for judge in sorted({m["judge"] for m in marks}):
        got = {m["item"]: m["grade"] in d["good"] for m in marks if m["judge"] == judge}
        ungraded = [p["item"] for p in plants if p["item"] not in got]
        faults = [p["item"] for p in plants if p["truth"] != "good" and got.get(p["item"])]
        refused = [p["item"] for p in plants if p["truth"] == "good" and got.get(p["item"]) is False]
        out[judge] = {"passed": not ungraded and len(faults) <= allowed and len(refused) <= allowed,
                      "faults_missed": faults, "good_refused": refused, "ungraded": ungraded}
    return out


# --- reading --------------------------------------------------------------------------------------------------------------

def table(d, rows):
    """{version: {item: (good, bad, doubtful)}}, {item: group}. good and bad are 0..1: the referee's grade, else the judges' mean."""
    known, seen, group, versions = set(d["judges"]) | {d.get("referee")}, {}, {}, set()
    for x in d["comparisons"]:
        versions |= {x["base"], x["new"]}
    flagged = set()
    for r in rows:
        key = (r["item"], r["version"], r["judge"])
        if r["judge"] not in known:
            raise Stop(f"Grade by {r['judge']}, who is not in the design's judges. Correct the name or the design.")
        if r["grade"] not in d["grades"]:
            raise Stop(f"Unknown grade '{r['grade']}' for {r['item']}. The design allows {d['grades']}. Have it graded again.")
        if key in seen:
            raise Stop(f"{r['item']}, version {r['version']}, is graded twice by {r['judge']}. Keep the one that counts by your rules.")
        if group.setdefault(r["item"], r["group"]) != r["group"]:
            raise Stop(f"{r['item']} is in two groups ({group[r['item']]}, {r['group']}). Correct the grades file.")
        seen[key] = r["grade"]
        if r.get("flag"):
            flagged.add(key[:2])
    lost = [(i, v, j) for i in group for v in sorted(versions) for j in d["judges"] if (i, v, j) not in seen]
    if lost:
        raise Stop(f"{len(lost)} grades are missing, first {lost[:3]}. Leaving out what failed flatters the version that failed: grade "
                   "an answer that never came as not good, then read again.")
    out = {}
    for v in versions:
        out[v] = {}
        for i in group:
            marks = [seen[i, v, j] for j in d["judges"]]
            split = any(len({m in d.get(kind, []) for m in marks}) > 1 for kind in ("good", "bad"))
            if (i, v, d.get("referee")) in seen:
                marks = [seen[i, v, d["referee"]]]
            share = [sum(m in d.get(kind, []) for m in marks) / len(marks) for kind in ("good", "bad")]
            out[v][i] = (*share, split or (i, v) in flagged)
    return out, group


def differences(base, new, group, kind):
    per = defaultdict(list)
    for i, g in group.items():
        per[g].append(new[i][kind] - base[i][kind])
    return list(per.values())


def verdict(d, x, base, new, group, limit, other_ps=()):
    """The verdict on one comparison and the numbers behind it."""
    good, bad = (differences(base, new, group, kind) for kind in (0, 1))
    scale = len(d["judges"])
    mean, low, high = interval(good)
    p = sign_flip_p(good, scale)
    corrected = holm([p, *other_ps])[0] if x["claim"] == "better" else p
    out = {"difference": mean, "low": low, "high": high, "p": p, "p_corrected": corrected}
    out["bad_difference"], out["bad_low"], out["bad_high"] = interval(bad)
    too_bad = "bad_margin" in x and out["bad_high"] >= x["bad_margin"]
    if (corrected < limit if x["claim"] == "better" else high < 0) and mean < 0:
        return {**out, "verdict": "WORSE", "why": "the new version has fewer good answers, beyond chance"}
    shown = corrected < limit and mean > 0 if x["claim"] == "better" else low > -x["margin"]
    if shown and not too_bad:
        return {**out, "verdict": "BETTER" if x["claim"] == "better" else "NO WORSE", "why": "all conditions of the design are met"}
    if shown:
        why = (f"{d['bad'][0]} answers may have gone up by as much as {out['bad_high']:.1%}, and the design allows {x['bad_margin']:.0%}")
    elif x["claim"] == "better":
        why = f"p {corrected:.3f} is not under {limit}; this is not the same as no difference, which may be anything from {low:+.1%} to {high:+.1%}"
    else:
        why = f"the loss may be as large as {-low:.1%}, and the design allows {x['margin']:.0%}; this is not the same as worse"
    return {**out, "verdict": "NOT PROVEN", "why": why}


def lean(base, new, towards_new):
    """The same grades with every doubtful one counted for one side."""
    def settle(side, up):
        return {i: ((1.0, 0.0, q) if up else (0.0, 1.0 if b else 0.0, q)) if q else (g, b, q) for i, (g, b, q) in side.items()}
    return settle(base, not towards_new), settle(new, towards_new)


def grades_to_undo(judge_again, base, new, group):
    """Fewest undisputed grades that, if wrong, take the verdict away, found by always taking the most harmful next one.
    Returns (that number, how many such grades there are)."""
    first, base, new = judge_again(base, new), dict(base), dict(new)
    pool = [(i, "new") for i in group if new[i][0] == 1 and not new[i][2]] + [(i, "base") for i in group if base[i][0] == 0 and not base[i][2]]
    left, sums = defaultdict(list), Counter()
    for i, side in pool:
        left[group[i]].append((i, side))
    for i, g in group.items():
        sums[g] += new[i][0] - base[i][0]
    for k in range(1, len(pool) + 1):
        total, square = sum(sums.values()), sum(s * s for s in sums.values())
        g = min((g for g in left if left[g]), key=lambda g: (total - 1) / math.sqrt(square - 2 * sums[g] + 1 or 1e-9))
        i, side = left[g].pop()
        sums[g] -= 1
        if side == "new":
            new[i] = (0.0, *new[i][1:])
        else:
            base[i] = (1.0, *base[i][1:])
        if judge_again(base, new) != first:
            return k, len(pool)
    return None, len(pool)


def read(d, rows, look=None):
    check(d)
    look = look or len(d["looks"])
    if not 1 <= look <= len(d["looks"]):
        raise Stop(f"The design has {len(d['looks'])} look(s), not {look}.")
    t, group = table(d, rows)
    limit, planned = d["looks"][look - 1]["p"], d["looks"][look - 1]["items"]
    out = {"items": len(group), "groups": len(set(group.values())), "look": look, "limit": limit, "notes": [], "comparisons": []}
    if len(group) != planned:
        out["notes"].append(f"{len(group)} items were graded and the design says {planned} at look {look}: say why in the report.")
    ps = {x["name"]: sign_flip_p(differences(t[x["base"]], t[x["new"]], group, 0), len(d["judges"]))
          for x in d["comparisons"] if x["claim"] == "better"}
    for x in d["comparisons"]:
        base, new = t[x["base"]], t[x["new"]]
        others = [p for name, p in ps.items() if name != x["name"]]

        def decide(b, n, x=x, others=others):
            return verdict(d, x, b, n, group, limit, others)
        r = {"name": x["name"], "base": x["base"], "new": x["new"], **decide(base, new)}
        r["good"] = {v: sum(g for g, _, _ in t[v].values()) for v in (x["base"], x["new"])}
        r["bad"] = {v: sum(b for _, b, _ in t[v].values()) for v in (x["base"], x["new"])}
        doubtful = [(i, v) for v in (x["base"], x["new"]) for i in group if t[v][i][2]]
        r["doubtful"] = len(doubtful)
        r["holds_in_worst_case"] = all(decide(*lean(base, new, way))["verdict"] == r["verdict"] for way in (True, False))
        r["ask_a_person_about"] = [] if r["holds_in_worst_case"] else doubtful
        r["grades_to_undo"] = r["sample_for_a_person"] = None
        if r["verdict"] in ("BETTER", "NO WORSE"):
            k, pool = grades_to_undo(lambda b, n: decide(b, n)["verdict"], base, new, group)
            if k:
                r["grades_to_undo"] = k
                r["sample_for_a_person"] = 1 if k >= pool else math.ceil(math.log(0.05) / math.log(1 - k / pool))
        shown = r["verdict"] in ("BETTER", "NO WORSE")
        r["next"] = x["if_shown"] if shown else x["if_not_shown"] if look == len(d["looks"]) else f"go on to look {look + 1}"
        out["comparisons"].append(r)
    return out


# --- command line --------------------------------------------------------------------------------------------------------

def lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def show_plan(d, r):
    print(f"{d['question']}\nWhen nothing changed, this test says 'better' or 'worse' in {r['false_alarms']:.1%} of cases (aim: 5 %).")
    print("Chance of proving a true gain (first number: items of a group are unrelated; second: much alike):")
    for x in (x for x in r["chances"] if x["alike"] == ALIKE[0]):
        y = next(y for y in r["chances"] if y["alike"] == ALIKE[1] and y["gain"] == x["gain"])
        print(f"  {x['gain']:6.1%}   {x['found']:4.0%} / {y['found']:4.0%}   already at the first look {x['at_first_look']:4.0%} / {y['at_first_look']:4.0%}")
    for x in r["no_worse"]:
        print(f"  {x['name']}: 'no worse' is shown in {x['passes_if_equal']:.0%} of cases when both are truly equal (alike {x['alike']})")
    if r["minutes"]:
        print("Machine time to each look, minutes:", ", ".join(map(str, r["minutes"])))
    if not r["large_enough"]:
        print("TOO SMALL for the smallest gain worth having: add groups first, then items, or test something with a larger effect.")
    elif not r["safe"]:
        print("Large enough only when items of a group are unrelated. More groups help most; else say so in the report.")
    else:
        print("Large enough. Next: freeze this file (commit it) before any grade is seen, then run.")


def show_read(d, r):
    print(f"{r['items']} items in {r['groups']} groups, look {r['look']} of {len(d['looks'])}, limit p < {r['limit']}")
    for x in r["comparisons"]:
        b, n = x["base"], x["new"]
        print(f"\n{x['name']}: {n} against {b}: {x['verdict']}: {x['why']}")
        print(f"  good {x['good'][n]:g} against {x['good'][b]:g}: {x['difference']:+.1%} [{x['low']:+.1%} to {x['high']:+.1%}], p {x['p']:.4f}, "
              f"corrected {x['p_corrected']:.4f}")
        print(f"  bad  {x['bad'][n]:g} against {x['bad'][b]:g}: {x['bad_difference']:+.1%} [{x['bad_low']:+.1%} to {x['bad_high']:+.1%}]")
        if x["holds_in_worst_case"]:
            print(f"  {x['doubtful']} doubtful grades; the verdict is the same whichever way they fall, so nobody needs to look at them.")
        else:
            print(f"  {x['doubtful']} doubtful grades could change the verdict. Have a person settle these, blind, one at a time, and read again "
                  f"after each few: {x['ask_a_person_about'][:12]}")
        if x["grades_to_undo"]:
            n = x["sample_for_a_person"]
            print(f"  {x['grades_to_undo']} undisputed grades would have to be wrong to undo it. A person checking {n} of them, drawn at random, "
                  f"would very likely (95 %) meet one if so" + ("." if n <= 10 else ": more than 10, so say 'rests on the judges' or ask for that time."))
        print(f"  Next: {x['next']}")
    for note in r["notes"]:
        print("Note:", note)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="what", required=True)
    for name, files in (("plan", ()), ("judges", ("plants", "grades")), ("read", ("grades",))):
        s = sub.add_parser(name)
        s.add_argument("design")
        for f in files:
            s.add_argument(f)
        if name == "read":
            s.add_argument("--look", type=int)
    a = ap.parse_args(argv)
    try:
        with open(a.design, encoding="utf-8") as f:
            d = json.load(f)
        if a.what == "plan":
            show_plan(d, plan(d))
        elif a.what == "read":
            show_read(d, read(d, lines(a.grades), a.look))
        else:
            result = judge_check(d, lines(a.plants), lines(a.grades))
            for judge, r in result.items():
                print(f"{judge}: {'PASSED' if r['passed'] else 'FAILED'}; faults let through {len(r['faults_missed'])} {r['faults_missed']}, "
                      f"good answers refused {len(r['good_refused'])} {r['good_refused']}, not graded {len(r['ungraded'])}")
            if not result or not all(r["passed"] for r in result.values()):
                print("Next: read the misses beside the answers, repair the instructions and grade again. Do not draw new judges until one passes.")
                return 1
    except Stop as e:
        print(f"compare: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"compare: {e.filename} is not there. Check the path and run again.", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"compare: a file is not valid JSON ({e}). Correct it and run again.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
