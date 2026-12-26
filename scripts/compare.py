#!/usr/bin/env python3
"""/compare: plan and read a test that compares versions of anything over the same items. Stdlib only, no model calls.

  compare.py plan   design.json                               can the test settle its question? chances and time
  compare.py judges design.json plants.jsonl grades.jsonl     did each judge catch the planted faults?
  compare.py read   design.json grades.jsonl [--look N] --plants plants.jsonl plant-grades.jsonl [--trial]
                                                              the verdicts, how sure they are, what a person must check

design.json and the line formats: skills/compare/references/files.md. Every item is answered by every version, so versions
are compared item by item. Items that belong together (questions on one document, tasks from one repo) form a group, and
the group is what counts: the interval is cluster-robust with t on groups - 1, p is a sign-flip test over groups.

`read` gives a result only for a design that git shows was fixed beforehand and for judges that passed their planted answers.
Anything else it refuses, or with --trial shows marked TRIAL ONLY.
"""
import argparse, json, math, random, subprocess, sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import gates  # noqa: E402

FALSE_ALARMS = 0.0575  # 5 % plus the noise of the simulation
ALIKE = (0.0, 0.15)    # share of the spread that belongs to the group: none, and a common high value
MIXES = 200            # random ways for doubtful grades to fall, beside the two extremes
RARE = 50              # up to this many differing items on one side the exact limit for rare events is also applied
OUTCOMES = ((1.0, 0.0), (0.0, 0.0), (0.0, 1.0))  # good, neither, bad
SHOWN = ("BETTER", "NO WORSE")
LIKELY = 0.8           # a bar that a version which changed nothing would meet less often than this is a weak bar
BY_HAND = 10           # more undisputed grades than this to check, and the verdict rests on the judges
EXEMPT = {"program", "person"}  # need no planted answers: a program does not judge, and a person has the last word
TRUTHS = ("good", "not good", "bad")  # what a planted answer is; "bad" must get a grade of the design's bad list
FEWEST = 12            # planted answers of a kind below which a judge is not tested at all


class Stop(Exception):
    """Cannot go on; the message says why and what to do."""


# --- statistics ---------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=None)
def t_value(p, df):
    """Two-sided critical value of t. With t = sqrt(df) tan(a), the share between -a and a is an integral of cos^(df-1)."""
    if df > 200:
        z = NormalDist().inv_cdf(1 - p / 2)
        return z + (z ** 3 + z) / (4 * df)

    def area(top, n=400):
        h = top / n
        return h / 3 * sum((1 if i in (0, n) else 4 if i % 2 else 2) * math.cos(i * h) ** (df - 1) for i in range(n + 1))
    whole, low, high = area(math.pi / 2), 0.0, math.pi / 2
    for _ in range(45):
        mid = (low + high) / 2
        low, high = (mid, high) if area(mid) < (1 - p) * whole else (low, mid)
    return math.sqrt(df) * math.tan((low + high) / 2)


@lru_cache(maxsize=4096)
def rare_upper(k, n, a):
    """The largest rate at which `k` or fewer events among `n` unrelated items still happen with chance `a` (the exact
    binomial limit of Clopper and Pearson). No event at all: 1 - a^(1/n)."""
    if k >= n:
        return 1.0

    def at_most_k(rate):
        log_in, log_out = math.log(rate), math.log1p(-rate)
        return sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_in + (n - i) * log_out)
                   for i in range(k + 1))
    low, high = 1e-12, 1 - 1e-12
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if at_most_k(mid) > a else (low, mid)
    return high


def interval(groups, p=0.05):
    """Mean difference per item and its 1 - p interval. groups: a list of lists of item differences.

    The spread between groups gives the width, but a handful of differing items gives a tiny spread that says nothing about
    rare events. So each end is at least as far out as the exact limit for the events on its side: below the mean by what
    the losses seen still allow, above it by what the wins seen still allow (no event: 1 - (p/2)^(1/items)). Before
    24 Dec 2026 only the no-event limit was used, and a loss as large as the margin passed as "no worse" in 10 % of cases
    where 2.5 % was meant. In the no-event limit items that share a group count for less: as items / (1 + (items per
    group - 1) * 0.15), the tool's value for items that are much alike (ALIKE). No difference seen in 160 items of 47
    groups then proves 3.1 %, not 2.3 %; if a group's items always agreed it would be 7.5 %, which no data can rule out.
    Once events are seen, their spread between groups is in the first width, so the exact limit counts every item."""
    n, g = sum(map(len, groups)), len(groups)
    mean = sum(map(sum, groups)) / n
    if g < 2:
        return mean, -1.0, 1.0
    spread = sum((sum(v) - mean * len(v)) ** 2 for v in groups)
    half = t_value(p, g - 1) * math.sqrt(g / (g - 1) * spread) / n

    worth = round(n / (1 + (n / g - 1) * ALIKE[-1]), 6)

    def least(events):
        k = math.ceil(events - 1e-9)
        return max(1 - (p / 2) ** (1 / worth), rare_upper(k, n, p / 2) - k / n if k <= RARE else 0.0)
    down = max(half, least(-sum(x for v in groups for x in v if x < 0)))
    up = max(half, least(sum(x for v in groups for x in v if x > 0)))
    return mean, max(-1.0, mean - down), min(1.0, mean + up)


def sign_flip_p(groups, scale):
    """Two-sided p: how often random signs on the group totals give a sum at least this far from zero. Exact up to 200
    groups that differ, a normal approximation above."""
    sums = [s for s in (round(sum(v) * scale) for v in groups) if s]
    seen, ways = abs(sum(sums)), {0: 1}
    if len(sums) > 200:
        return 2 * (1 - NormalDist().cdf(seen / math.sqrt(sum(s * s for s in sums))))
    for s in sums:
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


def sample_size(pool, wrong):
    """Smallest random sample, without putting back, that meets one of `wrong` among `pool` in 95 % of cases."""
    miss = 1.0
    for n in range(pool - wrong + 1):
        if miss <= 0.05:
            return n
        miss *= (pool - wrong - n) / (pool - n)
    return pool - wrong + 1


# --- design ---------------------------------------------------------------------------------------------------------------

def check(d):
    lost = [k for k in ("question", "good", "grades", "judges", "comparisons", "looks", "groups", "differ", "smallest_useful", "sets")
            if not d.get(k)]
    if lost:
        raise Stop(f"The design has no {', '.join(lost)}. Fill these in (skills/compare/references/files.md) and run again.")
    unknown = set(d["good"] + d.get("bad", [])) - set(d["grades"])
    if unknown:
        raise Stop(f"good and bad name grades that are not in grades: {sorted(unknown)}. Make the lists agree.")
    if d["sets"].get("tuning") and d["sets"]["tuning"] == d["sets"].get("held_out"):
        raise Stop("The tuning set and the held-out set are the same. A version chosen on a set scores too high on it: "
                   "collect new items, from other groups, for the final test.")
    shares = {k: d[k] for k in ("differ", "smallest_useful", "bad_differ") if k in d}
    shares.update({f"p of look {i + 1}": look.get("p") for i, look in enumerate(d["looks"])})
    loose = [look["p"] for look in d["looks"] if isinstance(look.get("p"), (int, float)) and 0.05 < look["p"] < 1]
    if loose:
        raise Stop(f"A look has the limit p {loose[0]}. No look may be looser than 0.05; several looks need stricter limits still "
                   "(`plan` checks them together).")
    names = [x.get("name") for x in d["comparisons"]]
    if len(set(names)) < len(names):
        raise Stop(f"Two comparisons have the same name ({sorted(n for n in set(names) if names.count(n) > 1)}). Give each its own name: "
                   "results are kept by name, and one would hide the other.")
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
        if "bad_margin" in x and not (d.get("bad") and d.get("bad_differ")):
            raise Stop(f"{name} limits bad answers. That needs the list bad (which grades are bad) and bad_differ (the share of "
                       "items on which two versions differ in being bad; 0.10 when unknown).")
        shares.update({f"{k} of {name}": x[k] for k in ("margin", "bad_margin") if k in x})
        fewer = x.get("bad_expected", 0)
        if not isinstance(fewer, (int, float)) or not -1 < fewer <= 0:
            raise Stop(f"bad_expected of {name} is {fewer}. It says how many fewer bad answers the new version is expected to give, as a "
                       "share below zero: -0.05 for 5 points fewer. Leave it out when you expect no change.")
    for what, value in shares.items():
        if not isinstance(value, (int, float)) or not 0 < value < 1:
            raise Stop(f"{what} is {value}. Shares are given between 0 and 1: write 0.05 for 5 %.")


def group_shift(rng, gain, sd, differ):
    """One group's own gain: two values with this mean and spread, kept inside what `differ` allows."""
    if not sd or gain >= differ:
        return gain
    high, low = gain + sd, gain - sd
    if high > differ or low < -differ:
        high, low = differ, max(-differ, gain - sd * sd / (differ - gain))
    return high if rng.random() < (gain - low) / (high - low) else low


def simulate(d, gain, alike, runs, rng, claims=1, either=False):
    """How often a true `gain` is called better: (at any look, at the first look). Several claims are corrected as if equal.
    `either`: also count a call of worse, for the false alarms when nothing changed.

    Decided by the exact p that `read` uses. A normal approximation in its place overstated the chance by up to 9 points
    (review of 24 Dec 2026)."""
    items, groups, differ = d["looks"][-1]["items"], d["groups"], d["differ"]
    limits = [(look["items"], look["p"] / claims) for look in d["looks"]]
    sd = math.sqrt(alike * max(differ - gain ** 2, 0))
    any_look = first = 0
    for _ in range(runs):
        shift = [group_shift(rng, gain, sd, differ) for _ in range(groups)]
        order = [i % groups for i in range(items)]
        rng.shuffle(order)
        sums, done = [0] * groups, 0
        for look, (n, p) in enumerate(limits):
            for g in order[done:n]:
                u = rng.random()
                sums[g] += (u < (differ + shift[g]) / 2) - (u > 1 - (differ - shift[g]) / 2)
            done = n
            if any(sums) and (either or sum(sums) > 0) and sign_flip_p([[s] for s in sums], 1) < p:
                any_look += 1
                first += look == 0
                break
    return any_look / runs, first / runs


def stays_inside(d, margin, differ, alike, look, runs=400, change=0.0):
    """Chance that the whole interval stays inside a margin: simulated with the interval `read` uses. `change` is the true
    change towards the margin: 0 when nothing changed, below 0 when the version is better by that much (fewer bad answers).
    (A formula stood here until 24 Dec 2026; it promised 61 % where the interval could never be that narrow.)"""
    n, count, rng, inside = look["items"], d["groups"], random.Random(2), 0
    sd = math.sqrt(alike * differ)
    for _ in range(runs):
        shift = [group_shift(rng, -change, sd, differ) for _ in range(count)]
        groups = [[] for _ in range(count)]
        for i in range(n):
            u, g = rng.random(), i % count
            groups[g].append(float((u < (differ + shift[g]) / 2) - (u > 1 - (differ - shift[g]) / 2)))
        inside += interval([v for v in groups if v], look["p"])[1] > -margin
    return inside / runs


def weak_bars(no_worse, bad_limit):
    """The bars a version would often fail although it did all that was asked of it. Each is one line for the plan."""
    out = [f"{x['name']}: 'no worse' would be shown in only {x['passes_if_equal']:.0%} of cases even when both versions are truly equal"
           for x in no_worse if x["alike"] == ALIKE[0] and x["passes_if_equal"] < LIKELY]
    for x in bad_limit:
        chance, fewer = x.get("passes_if_expected", x["passes_if_unchanged"]), -x.get("expected", 0)
        if chance < LIKELY:
            out.append(f"{x['name']}: its limit on bad answers would fail a version with "
                       f"{f'{fewer:.0%} fewer' if fewer else 'exactly as many'} bad answers in {1 - chance:.0%} of cases")
    return out


def plan(d, runs=4000):
    check(d)
    rng, claims = random.Random(1), max(1, sum(x["claim"] == "better" for x in d["comparisons"]))
    strictest = min(look["p"] for look in d["looks"][-1:]) / claims
    if 2 / 2 ** d["groups"] >= strictest:
        raise Stop(f"{d['groups']} groups can never give a p under {strictest:.3f}, whatever happens. Use more groups: 12 at the "
                   "very least, 30 or more for a sound interval.")
    false_alarms = simulate(d, 0.0, ALIKE[0], 2 * runs, rng, either=True)[0]
    if false_alarms > FALSE_ALARMS:
        raise Stop(f"With these looks {false_alarms:.1%} false alarms are to be expected when nothing changed, not 5 %. Looking more than "
                   "once needs stricter limits: for example p 0.02 at 100 items and 0.042 at 160, or one look with p 0.05.")
    useful = d["smallest_useful"]
    chances, gains = [], any(x["claim"] == "better" for x in d["comparisons"])
    for alike in ALIKE if gains else ():  # a design that claims no gain needs no chance of proving one
        for gain in (useful * f for f in (0.67, 1.0, 1.33)):
            if gain <= d["differ"]:
                found, first = simulate(d, gain, alike, runs, rng, claims)
                chances.append({"gain": gain, "alike": alike, "found": found, "at_first_look": first})
    at_useful = {x["alike"]: x["found"] for x in chances if x["gain"] == useful}
    seconds, last = sum(d.get("seconds", {}).values()), d["looks"][-1]
    strict95, checks = [{**look, "p": 0.05} for look in d["looks"]], max(100, min(400, runs // 5))
    no_worse = [{"name": x["name"], "alike": a, "passes_if_equal": stays_inside(d, x["margin"], d["differ"], a, last, checks)}
                for x in d["comparisons"] if x["claim"] == "no worse" for a in ALIKE]
    bad_limit = []
    for x in (x for x in d["comparisons"] if "bad_margin" in x):
        def passes(look, change=0.0, x=x):
            return stays_inside(d, x["bad_margin"], d["bad_differ"], ALIKE[0], look, checks, change)
        bad_limit.append({"name": x["name"], "passes_if_unchanged": passes(strict95[-1]), "at_first_look": passes(strict95[0])})
        if x.get("bad_expected"):
            bad_limit[-1].update(expected=x["bad_expected"], passes_if_expected=passes(strict95[-1], x["bad_expected"]))
    large_enough, weak = not gains or at_useful.get(ALIKE[0], 0) >= 0.8, weak_bars(no_worse, bad_limit)
    return {"false_alarms": false_alarms, "chances": chances, "large_enough": large_enough,
            "safe": not gains or at_useful.get(ALIKE[1], 0) >= 0.8, "weak_bars": weak, "ready": large_enough and not weak,
            "no_worse": no_worse, "bad_limit": bad_limit,
            "minutes": [round(look["items"] * seconds / 60) for look in d["looks"]] if seconds else None}


# --- judges ---------------------------------------------------------------------------------------------------------------

def well_formed(d, plants, marks):
    """Stops on planted answers that cannot test anyone: a plant twice, a truth that is no truth, a grade twice or unknown."""
    seen = set()
    for p in plants:
        if p["truth"] not in TRUTHS:
            raise Stop(f"Plant {p['item']} has the truth '{p['truth']}'. Use one of {', '.join(TRUTHS)}.")
        if p["item"] in seen:
            raise Stop(f"Plant {p['item']} is in the file twice. Keep one.")
        seen.add(p["item"])
    seen = set()
    for m in marks:
        if m["grade"] not in d["grades"]:
            raise Stop(f"Unknown grade '{m['grade']}' for plant {m['item']}. The design allows {d['grades']}. Have it graded again.")
        if (m["item"], m["judge"]) in seen:
            raise Stop(f"Plant {m['item']} is graded twice by {m['judge']}. Keep the grade given in the packs.")
        seen.add((m["item"], m["judge"]))


def judge_check(d, plants, marks):
    """For each judge: did it refuse good plants, let faulty ones through, or call a bad answer something milder? A truth of
    "bad" asks for a grade from the design's bad list: a judge who calls every wrong answer "partly" would hide a rise in
    bad answers. Each kind of miss is allowed once in 8 plants of its kind, and never more than plants_allowed (3)."""
    well_formed(d, plants, marks)
    most, out = d.get("plants_allowed", 3), {}
    good, faulty = [p["item"] for p in plants if p["truth"] == "good"], [p["item"] for p in plants if p["truth"] != "good"]
    bad = [p["item"] for p in plants if p["truth"] == "bad"]
    for judge in sorted({m["judge"] for m in marks} | set(d.get("judges", [])) - EXEMPT):  # a judge the design names and nobody checked fails
        got = {m["item"]: m["grade"] for m in marks if m["judge"] == judge}
        ungraded = [i for i in good + faulty if i not in got]
        faults = [i for i in faulty if got.get(i) in d["good"]]
        refused = [i for i in good if i in got and got[i] not in d["good"]]
        mild = [i for i in bad if i in got and got[i] not in d["good"] and got[i] not in d.get("bad", [])]
        passed = not ungraded and all(len(missed) <= min(most, len(kind) // 8)
                                      for missed, kind in ((faults, faulty), (refused, good), (mild, bad)))
        out[judge] = {"passed": passed, "faults_missed": faults, "good_refused": refused, "bad_not_called_bad": mild, "ungraded": ungraded}
    return out


def unchecked_judges(d, rows, plants, marks):
    """Why the grades cannot be trusted yet: every judge who graded, the referee included, must have passed the planted
    answers. Empty when all did. The printed warning that this used to be was left out of the first real report."""
    used = sorted({r["judge"] for r in rows if isinstance(r, dict) and isinstance(r.get("judge"), str)} - EXEMPT)
    if not used:
        return []
    if plants is None:
        return [f"The judges ({', '.join(used)}) were not checked with planted answers. Pass both files: --plants plants.jsonl "
                "plant-grades.jsonl (forms: skills/compare/references/files.md). A test scored by a program names its judge \"program\"."]
    checked, out = judge_check(d, plants, marks), []
    count = {kind: sum(p["truth"] == kind for p in plants) for kind in TRUTHS}
    if count["good"] < FEWEST or count["not good"] + count["bad"] < FEWEST:
        out.append(f"There are {count['good']} good and {count['not good'] + count['bad']} faulty planted answers. A judge is tested by at "
                   f"least {FEWEST} of each (the skill asks for 24): fewer check nothing. Plant more, in the same packs, and grade again.")
    if count["bad"] < FEWEST and any("bad_margin" in x for x in d["comparisons"]):
        out.append(f"The design limits bad answers, and only {count['bad']} planted answers have the truth \"bad\". Give at least {FEWEST} "
                   f"faulty plants whose right grade is one of {d.get('bad')} the truth \"bad\": a judge who calls such answers something "
                   "milder would hide a rise in bad answers.")
    for judge in used:
        r = checked.get(judge)
        if not r or len(r["ungraded"]) == len(plants):
            out.append(f"{judge} graded none of the planted answers. Have {judge} grade them, in the same packs as the real answers.")
        elif not r["passed"]:
            out.append(f"{judge} FAILED the planted answers: {len(r['faults_missed'])} faults let through, {len(r['good_refused'])} good answers "
                       f"refused, {len(r['bad_not_called_bad'])} bad answers called something milder, {len(r['ungraded'])} not graded. Repair "
                       "the instructions and grade again; do not draw new judges until one passes.")
    return out


# --- gates ----------------------------------------------------------------------------------------------------------------

PLANTED = 48  # the skill asks for 24 good and 24 faulty ones


def amount(d):
    """(answers, grades by a model) of the whole test. A version that stands in two comparisons is answered once. The referee's
    grades are left out: how many answers the judges split on is not known before."""
    versions = {x[side] for x in d["comparisons"] for side in ("base", "new")}
    answers, judges = d["looks"][-1]["items"] * len(versions), len(set(d["judges"]) - EXEMPT)
    return answers, (answers + PLANTED) * judges if judges else 0


def show_gates(d, r):
    """The steps before a run, after the sizes. True when none is open."""
    g = gates.check(d, *amount(d), minutes=r["minutes"][-1] if r["minutes"] else None)
    print("\n" + gates.sum_line(g))
    if g["tier"] == "large" and len(d["looks"]) == 1:
        g["notes"].append("One look only. A plan with two looks (section 4 of the skill) can end a clear result early.")
    for note in g["notes"]:
        print("Note:", note)
    if g["refused"]:
        print("NOT READY: these steps come before the run, in this order:")
        for line in g["refused"]:
            print(f"  {line}")
        print("Next: do the first one, write it in the design and run `plan` again (fields: skills/compare/references/files.md).")
    return not g["refused"]


# --- freeze ---------------------------------------------------------------------------------------------------------------

def git(folder, *args):
    """(exit code, output) of a git command in `folder`; code None when git cannot be run."""
    try:
        r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    except OSError:
        return None, ""
    return r.returncode, r.stdout.strip()


def not_frozen(design, grades):
    """Why nothing shows that the design was fixed before the grades; empty when git shows it. The design must be committed
    and unchanged, and the grades must be committed in the same repository in a later commit than the design's last.
    That is evidence of the order of the commits, not of what was seen when: it stops the honest slip, not a determined
    one. A rule kept only in prose was not checked by anything in the first real test."""
    design = Path(design).resolve()
    folder, name = design.parent, design.name
    if git(folder, "rev-parse", "--is-inside-work-tree") != (0, "true"):
        return [f"{name} is not in a git repository (or git is not installed), so nothing shows it was fixed before the grades. Keep the "
                "test's files under git: git init, then commit the design before any grade is seen."]
    if git(folder, "ls-files", "--error-unmatch", "--", name)[0] != 0:
        return [f"{name} is not committed. Commit it before any grade is seen: git add {name}, then git commit. A design committed only "
                "after its grades were seen is not frozen: say so in the report."]
    if git(folder, "status", "--porcelain", "--", name)[1]:
        return [f"{name} was changed after its last commit. Take the change back (git checkout -- {name}); if no grade exists yet, commit it instead."]
    if grades:
        grades = Path(grades).resolve()
        if git(grades.parent, "rev-parse", "--show-toplevel") != git(folder, "rev-parse", "--show-toplevel"):
            return [f"{grades.name} is in another repository than {name}, or in none, so git cannot show which came first. Keep the "
                    "design and the grades in one repository."]
        added = git(grades.parent, "log", "--diff-filter=A", "--format=%H", "--", grades.name)[1].split()
        last = git(folder, "log", "-1", "--format=%H", "--", name)[1]
        if not added or not last:
            return [f"{grades.name} is not committed, so git cannot show that the design came first. Commit the grades as they were "
                    f"made (git add {grades.name}, git commit), in a later commit than the design, and read again."]
        if added[-1] == last:
            return [f"{name} and {grades.name} came in with the same commit ({last[:7]}), so git cannot show that the design came first. "
                    "Say in the report that the design was not frozen, or run it on new items with the design committed first."]
        if git(folder, "merge-base", "--is-ancestor", last, added[-1])[0] != 0:
            return [f"{name} was committed again ({last[:7]}) after the grades were first committed ({added[-1][:7]}). After the first grade a "
                    f"design does not change: put back the design as it was (git log -- {name} lists its versions), or run the changed design on new items."]
    return []


def off_plan(d, rows, look):
    """Why this reading is not one of the planned looks; empty when it is. Each look's limit holds only at its planned
    size, so a reading at another size is an unplanned look, whatever number it is given."""
    if not isinstance(look, int) or not 1 <= look <= len(d["looks"]):
        return []  # `read` says what is wrong with the look itself
    items, planned = len({r["item"] for r in rows if isinstance(r, dict) and "item" in r}), d["looks"][look - 1]["items"]
    if items == planned or not items:
        return []
    return [f"{items} items are graded and look {look} is planned at {planned}. A reading at another size is an unplanned look: its "
            f"limit does not hold. Read when exactly {planned} items are graded; if some could not be run, settle each as the skill says "
            "(no answer from the version: grade it not good; the equipment failed: run it again)."]


# --- reading --------------------------------------------------------------------------------------------------------------

def table(d, rows):
    """{version: {item: (good, bad, doubt)}}, {item: group}. good and bad are 0..1; doubt holds the outcomes still possible: those
    the judges gave when they are split, any when a program flagged the answer, none when it is settled. A person's grade counts
    first and ends the doubt; then the referee's, which leaves it standing; then the mean of the judges."""
    if not rows:
        raise Stop("There are no grades to read. Check the file, then run again.")
    known, seen, group, flagged = {*d["judges"], d.get("referee"), "person"}, {}, {}, set()
    versions = {v for x in d["comparisons"] for v in (x["base"], x["new"])}
    for n, r in enumerate(rows, 1):
        lost = [k for k in ("item", "group", "version", "judge", "grade") if not isinstance(r, dict) or k not in r]
        if lost:
            raise Stop(f"Line {n} of the grades has no {', '.join(lost)}. The form is in skills/compare/references/files.md.")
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
        raise Stop(f"{len(lost)} grades are missing, first {lost[:3]}. Leaving out what failed flatters the version that failed: when the "
                   "version itself gave no answer, grade it as not good; when the test equipment failed, run it again.")
    out = {}
    for v in versions:
        out[v] = {}
        for i in group:
            marks = [seen[i, v, j] for j in d["judges"]]
            given = {(float(m in d["good"]), float(m in d.get("bad", []))) for m in marks}
            doubt = OUTCOMES if (i, v) in flagged else tuple(sorted(given, reverse=True)) if len(given) > 1 else ()
            for judge in (d.get("referee"), "person"):
                if (i, v, judge) in seen:
                    marks, doubt = [seen[i, v, judge]], () if judge == "person" else doubt
            out[v][i] = (*(sum(m in d.get(kind, []) for m in marks) / len(marks) for kind in ("good", "bad")), doubt)
    return out, group


def differences(base, new, group, kind):
    per = defaultdict(list)
    for i, g in group.items():
        per[g].append(new[i][kind] - base[i][kind])
    return list(per.values())


def verdict(d, x, base, new, group, limit, other_ps=()):
    """The verdict on one comparison and the numbers behind it. 'better' is decided by p, 'no worse' by the interval at the
    look's level, the limit on bad answers by a 95 % interval."""
    better, good = x["claim"] == "better", differences(base, new, group, 0)
    mean, low, high = interval(good, 0.05 if better else limit)
    p = sign_flip_p(good, len(d["judges"]))
    corrected = holm([p, *other_ps])[0] if better else p
    out = {"difference": mean, "low": low, "high": high, "p": p, "p_corrected": corrected}
    out["bad_difference"], out["bad_low"], out["bad_high"] = interval(differences(base, new, group, 1))
    shown = corrected < limit and mean > 0 if better else low > -x["margin"]
    if shown and out["bad_high"] >= x.get("bad_margin", 2):
        why = f"bad answers ({', '.join(d['bad'])}) may have gone up by as much as {out['bad_high']:.1%}, and the design allows {x['bad_margin']:.0%}"
        return {**out, "verdict": "NOT PROVEN", "why": why}
    if shown:
        sure_loss = not better and high < 0
        return {**out, "verdict": "BETTER" if better else "NO WORSE",
                "why": "slightly worse beyond chance, but inside the margin" if sure_loss else "all conditions of the design are met"}
    if mean < 0 and (corrected < limit if better else high < 0):
        return {**out, "verdict": "WORSE", "why": "the new version has fewer good answers, beyond chance"}
    if not better:
        why = f"the loss may be as large as {-low:.1%}, and the design allows {x['margin']:.0%}; this is not the same as worse"
    elif low > 0 or high < 0:
        why = (f"p {corrected:.3f} is not under {limit}, although the interval leaves out zero: a hint, not a proof, and not the same as no "
               "difference")
    else:
        why = f"p {corrected:.3f} is not under {limit}; this is not the same as no difference, which may be anything from {low:+.1%} to {high:+.1%}"
    return {**out, "verdict": "NOT PROVEN", "why": why}


def holds(judge, base, new, now):
    """Is the verdict the same with every doubtful grade against the new version, for it, and in many random mixes?"""
    doubt = [(side, i, g[2]) for side, grades in ((0, base), (1, new)) for i, g in grades.items() if g[2]]
    if not doubt:
        return True
    rng = random.Random(1)

    def best(outcomes):
        return max(outcomes, key=lambda o: o[0] - o[1])

    def worst(outcomes):
        return min(outcomes, key=lambda o: o[0] - o[1])
    ways = [[(worst if side else best)(o) for side, _, o in doubt], [(best if side else worst)(o) for side, _, o in doubt]]
    ways += [[rng.choice(o) for _, _, o in doubt] for _ in range(MIXES)]
    for way in ways:
        sides = (dict(base), dict(new))
        for (side, i, o), grade in zip(doubt, way):
            sides[side][i] = (*grade, o)
        if judge(*sides) != now:
            return False
    return True


def undo(judge, base, new, group, now, kind, better):
    """(at most this many undisputed grades must be wrong to take the verdict away, all such grades). kind 0: good answers that
    were not good; kind 1: bad answers that went unseen. The most harmful next one is taken each time."""
    flip = {(1, 0): lambda g: (0.0, *g[1:]), (0, 0): lambda g: (1.0, 0.0, g[2]), (1, 1): lambda g: (0.0, 1.0, g[2]), (0, 1): lambda g: (g[0], 0.0, g[2])}
    fits = {(1, 0): lambda g: g[0] == 1, (0, 0): lambda g: g[0] == 0, (1, 1): lambda g: g[1] == 0, (0, 1): lambda g: g[1] == 1}
    sides, sign = (base, new), -1 if kind == 0 else 1
    pool = [(side, i) for side in (1, 0) for i in group if not sides[side][i][2] and fits[side, kind](sides[side][i])]
    left, sums, size = defaultdict(list), defaultdict(float), defaultdict(int)
    for side, i in pool:
        left[group[i]].append((side, i))
    for i, g in group.items():
        sums[g] += new[i][kind] - base[i][kind]
        size[g] += 1
    n, count, squares = len(group), len(size), sum(v * v for v in size.values())
    t = t_value(0.05, max(count - 1, 1))
    total, a, b = sum(sums.values()), sum(s * s for s in sums.values()), sum(s * size[g] for g, s in sums.items())

    def edge(g, step):
        """The bound that decides (as harm: higher is worse) after `step` in group g."""
        new_total, new_a, new_b = total + step, a + 2 * step * sums[g] + 1, b + step * size[g]
        if kind == 0 and better:
            return -new_total / math.sqrt(new_a or 1e-9)
        mean = new_total / n
        return sign * mean + t * math.sqrt(max(0.0, new_a - 2 * mean * new_b + mean * mean * squares)) / n

    def after(k):
        changed = (dict(base), dict(new))
        for side, i in order[:k]:
            changed[side][i] = flip[side, kind](changed[side][i])
        return judge(*changed)
    order, tried = [], 8
    while len(order) < len(pool):
        g = max((g for g in left if left[g]), key=lambda g: edge(g, sign))
        total, a, b = total + sign, a + 2 * sign * sums[g] + 1, b + sign * size[g]
        sums[g] += sign
        order.append(left[g].pop())
        if len(order) == tried or len(order) == len(pool):
            if after(len(order)) != now:
                low, high = 0, len(order)
                while high - low > 1:
                    mid = (low + high) // 2
                    low, high = (mid, high) if after(mid) == now else (low, mid)
                return high, pool
            tried *= 2
    return None, pool


def read(d, rows, look=None, trial=()):
    """The verdicts. `trial` lists why this reading cannot be a result (design not frozen, judges not checked): every
    verdict is then marked and no action follows from it. Each comparison's `says` is the verdict with its limits, the
    words a report uses: NOT FIRM when doubtful grades could change it, RESTS ON THE JUDGES when more undisputed grades
    would have to be checked by hand than a person will."""
    check(d)
    if look is None and len(d["looks"]) == 1:
        look = 1
    if look is None or not 1 <= look <= len(d["looks"]):
        raise Stop(f"The design has {len(d['looks'])} looks, each with its own limit. Say which one this is: --look 1 to --look {len(d['looks'])}.")
    t, group = table(d, rows)
    limit, planned = d["looks"][look - 1]["p"], d["looks"][look - 1]["items"]
    size = defaultdict(int)
    for g in group.values():
        size[g] += 1
    out = {"items": len(group), "groups": len(size), "look": look, "limit": limit, "notes": [], "comparisons": [], "trial": list(trial)}
    judged, last = bool(set(d["judges"]) - EXEMPT), look == len(d["looks"])
    if len(group) != planned:
        out["notes"].append(f"{len(group)} items were graded and the design says {planned} at look {look}: say why in the report.")
    big = max(size, key=size.get)
    if size[big] >= len(group) / 4:
        out["notes"].append(f"Group {big} holds {size[big]} of {len(group)} items. The interval is then too narrow: trust p, and take more groups.")
    if len(size) < 15:
        out["notes"].append(f"Only {len(size)} groups: the interval is rough.")
    ps = {x["name"]: sign_flip_p(differences(t[x["base"]], t[x["new"]], group, 0), len(d["judges"]))
          for x in d["comparisons"] if x["claim"] == "better"}
    for x in d["comparisons"]:
        base, new = t[x["base"]], t[x["new"]]
        others = [p for name, p in ps.items() if name != x["name"]]

        def decide(b, n, x=x, others=others):
            v = verdict(d, x, b, n, group, limit, others)
            if len(group) < planned and v["verdict"] in SHOWN:  # the missing items may be the ones that go the other way
                why = (f"only {len(group)} of the {planned} items planned for this look are graded, and the rest could change it: "
                       "grade them, or change the looks in the design and say so in the report, then read again")
                return {**v, "verdict": "NOT PROVEN", "why": why}
            return v

        def judge(b, n, decide=decide):
            return decide(b, n)["verdict"]
        r = {"name": x["name"], "base": x["base"], "new": x["new"], **decide(base, new)}
        now, shown = r["verdict"], r["verdict"] in SHOWN
        r["good"] = {v: sum(g for g, _, _ in t[v].values()) for v in (x["base"], x["new"])}
        r["bad"] = {v: sum(b for _, b, _ in t[v].values()) for v in (x["base"], x["new"])}
        doubtful = [(i, v) for v in (x["base"], x["new"]) for i in group if t[v][i][2]]
        r["doubtful"], r["holds_in_worst_case"] = len(doubtful), holds(judge, base, new, now)
        r["ask_a_person_about"] = [] if r["holds_in_worst_case"] else doubtful
        r["undo"] = []
        for kind, what in ((0, "good answers"), (1, "bad answers")) if "bad_margin" in x else ((0, "good answers"),):
            k, pool = undo(judge, base, new, group, now, kind, x["claim"] == "better") if shown else (None, [])
            if k:
                drawn = random.Random(1).sample(pool, sample_size(len(pool), k))
                r["undo"].append({"about": what, "grades": k, "of": len(pool), "draw": [(i, x["new"] if side else x["base"]) for side, i in drawn]})
        r["firm"] = r["holds_in_worst_case"]
        limits = ["NOT FIRM"] if not r["firm"] else ["RESTS ON THE JUDGES"] if judged and any(len(u["draw"]) > BY_HAND for u in r["undo"]) else []
        r["says"] = ", ".join([now, *limits, *(["TRIAL ONLY"] if trial else [])])
        if trial:
            r["next"] = "nothing yet: a trial reading is not reported and not acted on. Put right what is listed at the top, then read again"
        elif not r["firm"] and shown and not last:
            r["next"] = (f"go on to look {look + 1} and require both looks to pass; write that down before any grade of look {look + 1} "
                         "exists")
        elif not r["firm"] and (shown or last):
            r["next"] = ("have a person settle the doubtful grades, blind, a few at a time (judge \"person\"), and read again; act only on "
                         "a verdict that holds")
        else:
            stop = last or (now == "WORSE" and r["firm"])  # shown worse at an early look: the matter is settled, the other way
            r["next"] = x["if_shown"] if shown else x["if_not_shown"] if stop else f"go on to look {look + 1}"
        out["comparisons"].append(r)
    return out


# --- command line --------------------------------------------------------------------------------------------------------

def lines(path):
    with open(path, encoding="utf-8-sig") as f:  # -sig: Windows PowerShell 5.1 writes a mark at the start
        return [json.loads(x) for x in f if x.strip()]


def show_plan(d, r):
    print(f"{d['question']}\nWhen nothing changed, this test says 'better' or 'worse' in {r['false_alarms']:.1%} of cases (aim: 5 %).")
    if r["chances"]:
        print("Chance of proving a true gain (first number: items of a group are unrelated; second: much alike):")
    for x in (x for x in r["chances"] if x["alike"] == ALIKE[0]):
        y = next(y for y in r["chances"] if y["alike"] == ALIKE[1] and y["gain"] == x["gain"])
        print(f"  {x['gain']:6.1%}   {x['found']:4.0%} / {y['found']:4.0%}   already at the first look {x['at_first_look']:4.0%} / {y['at_first_look']:4.0%}")
    for x in r["no_worse"]:
        print(f"  {x['name']}: 'no worse' is shown in {x['passes_if_equal']:.0%} of cases when both are truly equal (alike {x['alike']})")
    for x in r["bad_limit"]:
        print(f"  {x['name']}: its limit on bad answers lets a version with exactly as many bad answers pass in {x['passes_if_unchanged']:.0%} of cases "
              f"({x['at_first_look']:.0%} at the first look)" + (f", and one with {-x['expected']:.0%} fewer, as the design expects, in "
                                                                 f"{x['passes_if_expected']:.0%}" if "expected" in x else "")
              + ". This comes on top of the chances above; a version with fewer passes more often.")
    if r["minutes"]:
        print("Machine time to each look, minutes:", ", ".join(map(str, r["minutes"])))
    if not r["large_enough"]:
        print("TOO SMALL for the smallest gain worth having: add groups first, then items, or test something with a larger effect.")
    elif r["weak_bars"]:
        print("NOT READY: large enough for the gain, but a version that does all that is asked of it would often fail:")
        for bar in r["weak_bars"]:
            print(f"  {bar}")
        print("Next: add groups first, then items, until each is met in 80 % of cases. When that size cannot be afforded: leave a 'no worse' "
              "comparison out; for a limit on bad answers, set bad_expected to the fall you expect (-0.05 for 5 points fewer), now and with "
              "your reason in the design. Do not widen a margin to fit.")
    elif not r["safe"]:
        print("Large enough only when items of a group are unrelated. More groups help most; else say so in the report.")
    else:
        print("Large enough.")


def show_read(d, r):
    if r["trial"]:
        print("TRIAL ONLY, not a result. Do not report or act on what follows:")
        for why in r["trial"]:
            print(f"  - {why}")
    print(f"{r['items']} items in {r['groups']} groups, look {r['look']} of {len(d['looks'])}, limit p < {r['limit']}")
    for x in r["comparisons"]:
        b, n = x["base"], x["new"]
        print(f"\n{x['name']}: {n} against {b}: {x['says']}: {x['why']}")
        print(f"  good {x['good'][n]:g} against {x['good'][b]:g}: {x['difference']:+.1%} [{x['low']:+.1%} to {x['high']:+.1%}], p {x['p']:.4f}, "
              f"corrected {x['p_corrected']:.4f}")
        if d.get("bad"):
            print(f"  bad  {x['bad'][n]:g} against {x['bad'][b]:g}: {x['bad_difference']:+.1%} [{x['bad_low']:+.1%} to {x['bad_high']:+.1%}]")
        if x["holds_in_worst_case"]:
            print(f"  {x['doubtful']} doubtful grades" + (f"; the verdict is the same with all of them for either side and in {MIXES} random mixes, so "
                                                         "nobody needs to settle them." if x["doubtful"] else "."))
        else:
            ask = x["ask_a_person_about"]
            sides = ", ".join(f"{sum(v == side for _, v in ask)} on {side}" for side in (n, b))
            print(f"  {x['doubtful']} doubtful grades could change the verdict ({sides}). Have a person who has not seen this reading settle "
                  "them, blind, a few at a time; add each as a line with judge \"person\" and read again. They are (item, version):")
            for i in range(0, len(ask), 10):
                print("    " + ", ".join(f"{item} {v}" for item, v in ask[i:i + 10]))
        for u in x["undo"]:
            n = len(u["draw"])
            print(f"  Undisputed grades, {u['about']}: {u['grades']} of {u['of']} wrong ones, or fewer, would undo the verdict. A person who checks {n} drawn at "
                  "random meets one in 95 % of such cases. " + (f"Check these: {u['draw']}" if n <= BY_HAND else f"That is more than {BY_HAND}, so "
                                                                "the verdict RESTS ON THE JUDGES: report it in those words, or have a person check that many."))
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
            s.add_argument("--look", type=int, help="which of the planned looks this is; needed when there is more than one")
            s.add_argument("--plants", nargs=2, metavar=("PLANTS", "PLANT_GRADES"),
                           help="the planted answers and the judges' grades of them; needed unless a program did the scoring")
            s.add_argument("--trial", action="store_true",
                           help="show the numbers although the design is not frozen or the judges are not checked; every verdict is marked TRIAL ONLY")
    a = ap.parse_args(argv)
    try:
        with open(a.design, encoding="utf-8-sig") as f:
            d = json.load(f)
        if a.what == "plan":
            r = plan(d)
            show_plan(d, r)
            passed = show_gates(d, r)
            if r["ready"] and passed:
                print("Next: freeze this file (commit it) before any grade is seen, then run.")
            return 0 if r["ready"] and passed else 1
        if a.what == "read":
            rows = lines(a.grades)
            plants, marks = map(lines, a.plants) if a.plants else (None, None)
            check(d)
            look = 1 if a.look is None and len(d["looks"]) == 1 else a.look
            faults = not_frozen(a.design, a.grades) + off_plan(d, rows, look) + unchecked_judges(d, rows, plants, marks)
            if faults and not a.trial:
                raise Stop("this reading cannot stand as a result:\n" + "\n".join(f"  - {x}" for x in faults) + "\nPut these right and read again. "
                           "To see the numbers meanwhile, add --trial: every verdict is then marked TRIAL ONLY, not to be reported or acted on.")
            trial = faults or (["--trial was given: nothing is wrong with the design or the judges, read again without it for the result"]
                               if a.trial else [])
            r = read(d, rows, a.look, trial)
            show_read(d, r)
            if plants is not None and not faults:
                print(f"Judges, on {len(plants)} planted answers: " + "; ".join(
                    f"{j} let {len(c['faults_missed'])} faults through, refused {len(c['good_refused'])} good ones and called "
                    f"{len(c['bad_not_called_bad'])} bad ones something milder" for j, c in judge_check(d, plants, marks).items()))
            return 0 if not trial and all(x["firm"] for x in r["comparisons"]) else 1
        result = judge_check(d, lines(a.plants), lines(a.grades))
        for judge, r in result.items():
            print(f"{judge}: {'PASSED' if r['passed'] else 'FAILED'}; faults let through {len(r['faults_missed'])} {r['faults_missed']}, "
                  f"good answers refused {len(r['good_refused'])} {r['good_refused']}, bad answers called something milder "
                  f"{len(r['bad_not_called_bad'])} {r['bad_not_called_bad']}, not graded {len(r['ungraded'])}")
        if result and all(r["passed"] for r in result.values()):
            return 0
        print("Next: read the misses beside the answers, repair the instructions and grade again. Do not draw new judges until one passes.")
        return 1
    except Stop as e:
        print(f"compare: {e}", file=sys.stderr)
    except FileNotFoundError as e:
        print(f"compare: {e.filename} is not there. Check the path and run again.", file=sys.stderr)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"compare: a file is not valid JSON in UTF-8 ({e}). Save it as UTF-8, one JSON object a line for .jsonl, and run again.", file=sys.stderr)
    except (KeyError, TypeError, AttributeError) as e:
        print(f"compare: a field is missing or has the wrong form ({type(e).__name__}: {e}). Compare your files with "
              "skills/compare/references/files.md, then run again.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
