#!/usr/bin/env python3
"""More than two things at once: which design settles the question cheapest, and a combined test of several changes.

  python screen.py choose situation.json                                      sizes the designs that fit and names one, with its reason
  python screen.py rule rule.json                                             how often your own rule picks something that is not better
  python screen.py sheet design.json items.jsonl sheet.jsonl                  which mixes of the changes each item gets
  python screen.py read design.json sheet.jsonl grades.jsonl [--plants P G]   what each change does, and the final test to run

In the combined test (a two-level factorial in opposite pairs) every item is answered twice: with one mix of the changes, and with
the exact opposite mix. So every answer says something about every change. It finds candidates; `compare.py` proves them, on new items.
Forms: skills/compare/references/files.md. Python 3.9+, git, no packages, no model calls.
"""
import argparse, hashlib, json, math, random, sys
from itertools import product
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c  # noqa: E402
from compare import Stop, gates  # noqa: E402

FORWARD = 0.20   # p below which a change goes on to the final test: a missed change is lost, a useless one is only carried along
POWER = 0.80     # chance that a route finds every change that helps and then proves the package
Z = NormalDist()
HELPFUL = ("few", "half", "most")


# --- the combined test ------------------------------------------------------------------------------------------------------

def deal(items, k, seed):
    """[{item, group, mixes: [mix, opposite]}]; a mix is a string of 0 and 1, one place for each change. All 2^(k-1) pairs are
    dealt evenly, in shuffled rounds that run through the groups: with fewer pairs, changes that work together can make a
    useless one look useful."""
    rng, sheet, waiting = random.Random(seed), [], []
    pairs = ["0" + "".join(m) for m in product("01", repeat=k - 1)]
    for x in sorted(items, key=lambda x: (str(x["group"]), str(x["item"]))):
        if not waiting:
            waiting = rng.sample(pairs, len(pairs))
        a = waiting.pop()
        both = [a, a.translate(str.maketrans("01", "10"))]
        rng.shuffle(both)
        sheet.append({"item": x["item"], "group": x["group"], "mixes": both})
    return sheet


def as_comparison(d):
    """The screen as compare.py knows a design, for its checks of grades and judges."""
    return {**d, "comparisons": [{"name": "screen", "base": "first", "new": "second", "claim": "better", "if_shown": "take the changes that "
                                  "help to the final test", "if_not_shown": "keep today's version"}],
            "looks": [{"items": d["items"], "p": 0.05}]}


def check(d):
    lost = [k for k in ("changes", "items") if not d.get(k)]
    if lost:
        raise Stop(f"The design has no {', '.join(lost)}. A screen needs them (skills/compare/references/files.md).")
    names, k = d["changes"], len(d["changes"])
    if not 2 <= k <= 8 or len(set(names)) < k:
        raise Stop(f"changes holds {names}. A combined test takes 2 to 8 different ones; one change is a plain comparison (compare.py plan).")
    c.check(as_comparison(d))
    if 2 / 2 ** d["groups"] >= 0.05 / k:
        raise Stop(f"{d['groups']} groups can never show one of {k} changes, whatever happens. Use more groups: 12 at the very least, 30 or more for "
                   "a sound interval.")


def effects(d, sheet, rows):
    """For each change: good answers with it on less those with it off, the other changes half on, and what that shows."""
    names, mixes, given = d["changes"], {x["item"]: x["mixes"] for x in sheet}, []
    for r in rows:
        if isinstance(r, dict) and r.get("version") not in mixes.get(r.get("item"), ()):
            raise Stop(f"{r.get('item')} is graded for the mix {r.get('version')}, and the sheet gives it {mixes.get(r.get('item'), 'nothing')}. Correct "
                       "the grades file, or run that item with the mixes of the sheet.")
        given.append({**r, "version": ("first", "second")[mixes[r["item"]].index(r["version"])]} if isinstance(r, dict) else r)
    t, group = c.table(as_comparison(d), given)
    sides = []
    for j in range(len(names)):
        on, off = {}, {}
        for i in group:
            first_on = mixes[i][0][j] == "1"
            on[i], off[i] = (t["first"][i], t["second"][i]) if first_on else (t["second"][i], t["first"][i])
        sides.append((off, on))
    ps = [c.sign_flip_p(c.differences(off, on, group, 0), len(d["judges"])) for off, on in sides]
    words, out = {"BETTER": "HELPS", "WORSE": "HURTS"}, []
    for j, (off, on) in enumerate(sides):
        def decide(b, n, others=tuple(ps[:j] + ps[j + 1:])):
            return c.verdict(d, {"claim": "better"}, b, n, group, 0.05, others)

        def forward(b, n, decide=decide):
            v = decide(b, n)
            return v["p"] < FORWARD and v["difference"] > 0
        v = decide(off, on)
        firm = c.holds(forward, off, on, forward(off, on))
        says = words.get(v["verdict"], "NOT SHOWN") + ("" if firm else ", NOT FIRM")
        out.append({"name": names[j], "says": says, "forward": forward(off, on), "firm": firm,
                    **{f: v[f] for f in ("difference", "low", "high", "p", "p_corrected")}})
    return out


# --- choosing a design --------------------------------------------------------------------------------------------------------

class World:
    """Made-up items that behave as the situation says: a change alone lifts good answers by `gain`, and alters `differ` of the items.
    An item has its ease; each answer adds luck, and each change adds how this item takes it, as large as the luck. Two answers
    to one item share only its ease (they never share a change), so every average is one sum over the ease, without chance in it.
    (A random sample stood here first: its sizes gave 58 to 86 % where 80 % was promised.)"""
    STEPS = [(e / 20, Z.pdf(e / 20) / 20) for e in range(-90, 91)]

    def __init__(self, k, gain, differ, good_now):
        self.k, self.noise, self.lift = k, 1.0, 0.0
        low, high = 0.02, 30.0
        for _ in range(30):
            self.noise = (low + high) / 2
            self.line = -Z.inv_cdf(good_now) * (1 + self.noise ** 2) ** 0.5
            down, up = 0.0, 100.0
            for _ in range(30):
                self.lift = (down + up) / 2
                down, up = (down, self.lift) if self.moments(1, 0)[0] > gain else (self.lift, up)
            low, high = (low, self.noise) if self.moments(1, 0)[2] > differ else (self.noise, high)

    def rates(self, useful, idle):
        """The chance of a good answer at each ease, with so many changes on."""
        spread = self.noise * (useful + idle + 1) ** 0.5
        return [Z.cdf((e + self.lift * useful - self.line) / spread) for e, _ in self.STEPS]

    def between(self, on, off):
        """(mean, spread, mean square) of the difference between two answers to one item; on and off are (useful, idle)."""
        mean = square = 0.0
        for (_, w), p1, p0 in zip(self.STEPS, self.rates(*on), self.rates(*off)):
            mean, square = mean + w * (p1 - p0), square + w * (p1 + p0 - 2 * p1 * p0)
        return mean, max(square - mean ** 2, 1e-6) ** 0.5, square

    def moments(self, useful, idle):
        """A package of so many changes that help and so many that do nothing, against today."""
        return self.between((useful, idle), (0, 0))

    def opposite(self, useful):
        """In the combined test, the contrast of a change that helps, over all the mixes of the others."""
        mean = square = 0.0
        for u in range(useful):
            for i in range(self.k - useful + 1):
                w = _binomial(useful - 1, u, 0.5) * _binomial(self.k - useful, i, 0.5)
                m, _, q = self.between((u + 1, i), (useful - 1 - u, self.k - useful - i))
                mean, square = mean + w * m, square + w * q
        return mean, max(square - mean ** 2, 1e-6) ** 0.5, square


def passes(moments, n, p):
    """Chance that the exact sign-flip test on n items gives a p under this. Its sums move in whole answers, hence the 1."""
    mean, spread, square = moments
    return Z.cdf((mean * n - 1 - Z.inv_cdf(1 - p / 2) * (square * n) ** 0.5) / (spread * n ** 0.5))


SIZES = [round(12 * 1.12 ** i) for i in range(55)]  # 12 to about 5,500 items


def cheapest(first, final, per_first, wanted=POWER):
    """Smallest answers of a route: a first stage of n1 items and a final test of n2. first(n1) and final(n2) are chances."""
    best = None
    for n1 in SIZES:
        a = first(n1)
        if a < wanted:
            continue
        n2 = next((n for n in SIZES if a * final(n) >= wanted), None)
        if n2 and (best is None or n1 * per_first + 2 * n2 < best["answers"]):
            best = {"answers": n1 * per_first + 2 * n2, "first": n1, "final": n2, "items": n1 + n2}
    return best


def plain(moments, p=0.05):
    return next((n for n in SIZES if passes(moments, n, p) >= POWER), None)


def routes_for_changes(w):
    k, out = w.k, {"combined": {}, "one at a time": {}}
    for label, useful in zip(HELPFUL, (1, max(1, round(k / 2)), k)):
        idle = k - useful
        packs = [w.moments(useful, b) for b in range(idle + 1)]
        carried = [_binomial(idle, b, FORWARD / 2) for b in range(idle + 1)]

        def final(n, packs=packs, carried=carried):
            return sum(q * passes(m, n, 0.05) for q, m in zip(carried, packs))
        alone, mixed = w.moments(1, 0), w.opposite(useful)
        for route, m, per in (("one at a time", alone, k + 1), ("combined", mixed, 2)):
            out[route][label] = cheapest(lambda n, m=m, useful=useful: passes(m, n, FORWARD) ** useful, final, per)
    return out


def _binomial(n, b, p):
    ways = 1
    for i in range(b):
        ways = ways * (n - i) // (i + 1)
    return ways * p ** b * (1 - p) ** (n - b)


def routes_for_options(w, m):
    alone = w.moments(1, 0)
    gain, _, altered = alone
    n = plain(alone, 0.05 / m)
    rng = random.Random(6)
    draws = [[rng.gauss(0, 1) for _ in range(m)] for _ in range(1500)]
    each = (altered / 2) ** 0.5  # the options share today's answers, so only their own half of the variation parts them

    def best_picked(n1):
        lead = gain / each * n1 ** 0.5
        return sum(d[0] + lead > max(d[1:]) for d in draws) / len(draws)
    return {"all against today": {"few": {"answers": n * (m + 1), "first": n, "final": 0, "items": n} if n else None},
            "screen, then the best": {"few": cheapest(best_picked, lambda n2: passes(alone, n2, 0.05), m + 1)}}


def shared(x):
    """How many times the items are needed when some share a source, taken as much alike (the safe end that compare.py plans with)."""
    groups, stock = x.get("groups"), x.get("items_available")
    if groups is None:
        return 1.0
    if not stock or not isinstance(groups, int) or isinstance(groups, bool) or not 0 < groups <= stock:
        raise Stop(f"groups is {groups} with items_available {stock}. Give both: how many different sources (documents, customers) the items come "
                   "from, at most one for each item.")
    return 1 + (stock / groups - 1) * c.ALIKE[-1]


def provable(x):
    """The smallest gain, in whole points, for which some design fits the items and the limit; None when there is none."""
    room = min(0.5, 0.99 - x.get("good_now", 0.5))
    points = [g / 100 for g in range(math.ceil(x["smallest_useful"] * 100) + 1, int(room / 1.2 * 100) + 1)]

    def fits(gain):
        return choose({**x, "smallest_useful": gain, "differ": min(0.5, max(x.get("differ", 0.3), gain * 1.2))}, look_further=False)["choice"] != "no test"
    if not points or not fits(points[-1]):
        return None
    low, high = 0, len(points) - 1
    while low < high:
        mid = (low + high) // 2
        low, high = (low, mid) if fits(points[mid]) else (mid + 1, high)
    return points[low]


def rule(x):
    """A rule "the option with the largest lead wins when it leads by more than `lead`", tried where nothing is better and where one
    option is, beside "only when proven". Options share today's answers, so their leads move together."""
    n, differ, options, lead, gain = (x.get(k) for k in ("items", "differ", "options", "lead", "smallest_useful"))
    for name, v in (("differ", differ), ("lead", lead), ("smallest_useful", gain)):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v < 1:
            raise Stop(f"{name} is {v}. It is a share between 0 and 1: 0.03 for 3 points.")
    if not isinstance(n, int) or not isinstance(options, int) or n < 1 or not 1 <= options <= 20 or differ <= 0:
        raise Stop("A rule needs items (how many), options (1 to 20, how many are compared with today) and differ (share of items that change).")
    n, rng, runs = n / shared({**x, "items_available": n}), random.Random(3), 20000
    spread, bar = (differ / n) ** 0.5, Z.inv_cdf(1 - 0.05 / options / 2)
    count = [0, 0, 0, 0]
    for _ in range(runs):
        today = rng.gauss(0, 1)
        noise = [(rng.gauss(0, 1) + today) / 2 ** 0.5 * spread for _ in range(options)]
        for at, true in ((0, 0.0), (2, gain)):
            leads = [v + (true if j == 0 else 0.0) for j, v in enumerate(noise)]
            best = max(range(options), key=leads.__getitem__)
            right = at == 0 or best == 0
            count[at] += right and leads[best] > lead
            count[at + 1] += right and leads[best] > bar * spread
    return dict(zip(("by_lead", "by_proof", "finds_by_lead", "finds_by_proof"), (v / runs for v in count)))


def show_rule(x, r):
    print(f"{x['options']} option(s) against today on {x['items']} items, {x['differ']:.0%} of the items change:\n"
          f"  nothing is better:              a lead over {x['lead']:.0%} picks one in {r['by_lead']:.0%} of tests, proof in {r['by_proof']:.0%}\n"
          f"  one is better by {x['smallest_useful']:.0%}:          a lead over {x['lead']:.0%} finds it in {r['finds_by_lead']:.0%}, proof in {r['finds_by_proof']:.0%}")
    print("Next: ask what a wrong pick costs. Where the option costs more to build or run, ask for proof, and keep the simplest when there is none; where a "
          "wrong pick costs nothing, the lead may decide, and the report calls it a pick and not a finding. Fix the rule before any result.")


def choose(x, look_further=True):
    changes, options = x.get("changes"), x.get("options")
    named, gain = changes or options or [], x.get("smallest_useful")
    if bool(changes) == bool(options) or len(set(named)) < len(named) or (options and len(options) < 2) or len(named) > (8 if changes else 20):
        raise Stop("Give either changes (1 to 8 different ones that can be on together) or options (2 to 20 replacements for one thing).")
    if x.get("question", "which") not in ("which", "whether"):
        raise Stop('question is "which" (find the ones that matter) or "whether" (is the whole package better than today).')
    if x.get("helpful") not in (None, *HELPFUL):
        raise Stop(f"helpful says how many of the changes you expect to help: {', '.join(HELPFUL)}. Leave it out when you do not know.")
    guesses = [f"{k} {v} is a guess: take it from an earlier test or the pilot" for k, v in (("differ", 0.3), ("good_now", 0.5)) if k not in x]
    differ, good_now = x.get("differ", 0.3), x.get("good_now", 0.5)
    for name, v in (("smallest_useful", gain), ("differ", differ), ("good_now", good_now)):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 < v < 1:
            raise Stop(f"{name} is {v}. It is a share between 0 and 1: 0.15 for 15 points.")
    if not gain < differ <= 0.5 or good_now + gain >= 1:
        raise Stop(f"A gain of {gain} needs differ (the share of items that change, now {differ}) above it and at most 0.5, and room above good_now "
                   f"({good_now}). Correct the one that is wrong.")
    alike = shared(x)
    k, w = len(named), World(len(changes) if changes else 1, gain, differ, good_now)
    n = plain(w.moments(1, 0))
    package = {"answers": 2 * n, "first": 0, "final": n, "items": n} if n else None
    label = x.get("helpful") or "few"
    if options:
        routes = routes_for_options(w, k)
        order = sorted(routes, key=lambda r: routes[r]["few"]["answers"] if routes[r]["few"] else 1e9)
        why, label = "it needs the fewest answers to find and prove one option that is better", "few"
    elif k == 1 or x.get("question") == "whether":
        if x.get("clash"):
            raise Stop('"whether" asks about all the changes on together, and clash says that they cannot be. Ask "which", or give them as options.')
        routes, order, label, why = {"package": {"few": package}}, ["package"], "few", "one comparison settles it"
        if k > 1:
            why += ": everything on against today. It does not say which change did it; the next best does"
            others = routes_for_changes(w)
            routes.update(others)
            order += sorted(others, key=lambda r: others[r]["few"]["answers"] if others[r]["few"] else 1e9)
    else:
        routes = routes_for_changes(w)

        def cost(r, at):
            return routes[r][at]["answers"] if routes[r][at] else 1e9
        wins = [at for at in HELPFUL if cost("combined", at) < cost("one at a time", at)]
        if x.get("clash"):
            routes.pop("combined")
            order, why = ["one at a time"], "the changes cannot all be on together, and a combined test needs that"
        elif x.get("helpful"):
            order = sorted(routes, key=lambda r: cost(r, label))
            why = f"it needs the fewest answers when {label} of the changes help, as you expect"
        elif len(wins) == 3:
            order, why = ["combined", "one at a time"], "it needs fewer answers whether few or most of the changes help"
        else:
            order = ["one at a time", "combined"]
            why = ("a combined test costs less only when " + (" or ".join(wins) + " of the changes help" if wins else "never here")
                   + '. Expect that? Put "helpful": "few" in the file and choose again')
    for size in (s for sizes in routes.values() for s in sizes.values() if s and alike > 1):
        size.update({f: math.ceil(v * alike) for f, v in size.items()})
    price, limit, stock = x.get("per_answer", 0), x.get("limit"), x.get("items_available")

    def fits(r):
        size = routes[r][label]
        return bool(size) and not (limit and size["answers"] * price > limit) and not (stock and size["items"] > stock)
    open_routes = [r for r in order if fits(r)]
    if not open_routes:
        small = min((routes[r][label] for r in order if routes[r][label]), key=lambda s: s["answers"], default=None)
        need = f"the smallest needs {small['answers']:,} answers on {small['items']} items" if small else "none is within reach at any size tried"
        past = [f"the {stock:,} items you have"] if small and stock and small["items"] > stock else []
        if small and limit and small["answers"] * price > limit:
            past.append(f"the limit of {limit:,} tokens (it takes {small['answers'] * price:,})")
        need += ", over " + " and over ".join(past) if past else ""
        least = provable(x) if look_further else None
        reach = f"The smallest gain you can prove here is about {least:.0%}" if least else "No gain at all can be proved here"
        free = x.get("per_answer") == 0 and look_further
        return {"choice": "too small to prove it" if free else "no test", "runner_up": None, "routes": routes, "guesses": guesses, "at": label,
                "provable": least,
                "why": f"{need}. {reach}, not {gain:.0%}. "
                       + ("The answers cost nothing, so it may still be run where a choice must be made: say beforehand that it proves only a large "
                          "gain, and that without proof the simplest version stays" if free else
                          "Get more items, raise the limit with a reason, or do not run it: a test that cannot settle its question wastes what it "
                          'spends. If the answers cost nothing, put "per_answer": 0 in the file and choose again')}
    if open_routes[0] != order[0]:
        why = f"{order[0]} would need fewer answers but does not fit the limit or the items you have"
    return {"choice": open_routes[0], "runner_up": open_routes[1] if len(open_routes) > 1 else None, "routes": routes, "why": why, "guesses": guesses,
            "at": label, "grouped": "groups" in x}


NEXT = {"package": "write the design of one comparison (everything on against today) and run compare.py plan.",
        "one at a time": "try each change alone against today on the tuning items, take on those with p under 0.20, then prove them together "
                         "against today on new items (compare.py plan for the size).",
        "combined": "write a design with `changes` and `items` (the first number) and run screen.py sheet. Its read names the final test.",
        "all against today": "one design with a comparison for each option (compare.py plan).",
        "screen, then the best": "run every option and today on the tuning items, take the best one, then prove it against today on new items "
                                 "(compare.py plan for the size)."}


def show_choice(r, price):
    for name, sizes in r["routes"].items():
        for at, s in sizes.items():
            when = f", if {at} of the changes help" if len(sizes) > 1 else ""
            if s:
                cost = f", {s['answers'] * price:,} tokens" if price else ""
                steps = " then ".join(f"{n} items {what}" for n, what in ((s["first"], "to find" if s["final"] else "to prove"), (s["final"], "to prove")) if n)
                print(f"  {name}{when}: about {s['answers']:,} answers ({steps}){cost}")
            else:
                print(f"  {name}{when}: out of reach")
    print(f"\n{r['choice'].upper()}: {r['why']}." + (f" Next best: {r['runner_up']}." if r["runner_up"] else ""))
    for g in r["guesses"]:
        print(f"Note: {g}.")
    if r["choice"] in NEXT:
        what = "every change that helps" if len(next(iter(r["routes"].values()))) > 1 else "one that is better by that much"
        print(f"Sizes give an {POWER:.0%} chance to find {what} and prove it; " + (
            "items that share a source are counted as much alike." if r.get("grouped") else 'items that share a source need more: put "groups" in the file.')
              + f"\nNext: {NEXT[r['choice']]}")


# --- command line ---------------------------------------------------------------------------------------------------------

def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_sheet(a):
    d, items = load(a.design), c.lines(a.items)
    check(d)
    if len(items) != d["items"] or len({x["item"] for x in items}) < len(items):
        raise Stop(f"{a.items} holds {len(items)} items and the design plans {d['items']} different ones. Make them agree.")
    if len({x["group"] for x in items}) != d["groups"]:
        raise Stop(f"{a.items} holds {len({x['group'] for x in items})} groups and the design says {d['groups']}. Correct the design.")
    judges = len(set(d["judges"]) - c.EXEMPT)
    minutes = d["items"] * 2 * d["seconds_per_answer"] / 60 if d.get("seconds_per_answer") else None
    g = gates.check(d, 2 * d["items"], (2 * d["items"] + c.PLANTED) * judges if judges else 0, minutes)
    print(gates.sum_line(g))
    for note in g["notes"]:
        print("Note:", note)
    if g["refused"]:
        print("NOT READY: these steps come before the run, in this order:\n" + "\n".join("  " + x for x in g["refused"]))
        return 1
    if Path(a.sheet).exists():
        raise Stop(f"{a.sheet} is there already. A run list is made once; name a new file for a new test.")
    text = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in deal(items, len(d["changes"]), d.get("seed", 1)))
    Path(a.sheet).write_bytes(text.encode("utf-8"))
    d["sheet_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    Path(a.design).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{a.sheet}: {len(items)} items, 2 mixes each. A place in a mix is one of {d['changes']}, in this order; 1 is on.\n"
          "Next: commit the design and the sheet, run every item with both its mixes, and grade each answer under neutral ids "
          "(\"version\" in grades.jsonl is the mix).")
    return 0


def read(a):
    d, rows = load(a.design), c.lines(a.grades)
    check(d)
    if hashlib.sha256(Path(a.sheet).read_bytes()).hexdigest() != d.get("sheet_sha256"):
        raise Stop(f"{a.sheet} is not the sheet this design was frozen with (its hash differs). Take back the change; no reading is possible without it.")
    sheet = c.lines(a.sheet)
    plants, marks = map(c.lines, a.plants) if a.plants else (None, None)
    plan = as_comparison(d)
    faults = c.not_frozen(a.design, a.grades) + c.off_plan(plan, rows, 1) + c.unchecked_judges(plan, rows, plants, marks)
    if faults and not a.trial:
        raise Stop("this reading cannot stand as a result:\n" + "\n".join(f"  - {x}" for x in faults) + "\nPut these right and read again. To see the "
                   "numbers meanwhile, add --trial.")
    said = effects(d, sheet, rows)
    if a.trial:
        print("TRIAL ONLY, not a result. Do not report or act on what follows.")
    print("Good answers with each change on, less those with it off, the other changes half on:")
    for x in said:
        print(f"  {x['name']}: {x['says']}: {x['difference']:+.1%} [{x['low']:+.1%} to {x['high']:+.1%}], p {x['p']:.4f}, corrected {x['p_corrected']:.4f}"
              + (". TAKE FORWARD" if x["forward"] else ""))
    print("A change's effect may depend on the others: this is its average over them. HELPS and HURTS are corrected for the number of changes; "
          f"TAKE FORWARD is looser (p under {FORWARD}), so that a change that helps is not lost.")
    on = [x["name"] for x in said if x["forward"]]
    if any(not x["firm"] for x in said):
        print("NOT FIRM: the doubtful grades could change whether that change goes forward. Have a person settle them, blind, or take it forward.")
    if on:
        final = {"name": "final", "base": "today", "new": "today + " + " + ".join(on), "claim": "better", "if_shown": "ship these changes",
                 "if_not_shown": "keep today's version"}
        print("Next, on new items, with compare.py plan and read:\n  " + json.dumps(final, ensure_ascii=False)
              + "\nThat test is the proof; this one only picks. One of these changes may be a passenger that does nothing: say so in the report.")
    else:
        alone = ", ".join(x["name"] for x in said)
        print(f"Next: nothing goes forward. Keep today's version. Not shown is not the same as useless: one change can cancel another in a mix, and no "
              f"change was tried alone here ({alone}). Try one alone only when you have a reason to expect that.")
    return 1 if a.trial else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("choose").add_argument("situation")
    sub.add_parser("rule").add_argument("rule")
    s = sub.add_parser("sheet")
    r = sub.add_parser("read")
    for name in ("design", "items", "sheet"):
        s.add_argument(name)
    for name in ("design", "sheet", "grades"):
        r.add_argument(name)
    r.add_argument("--plants", nargs=2, metavar=("PLANTS", "PLANT_GRADES"))
    r.add_argument("--trial", action="store_true", help="show the numbers although the design is not frozen or the judges are not checked")
    a = ap.parse_args(argv)
    try:
        if a.what == "choose":
            x = load(a.situation)
            result = choose(x)
            show_choice(result, x.get("per_answer", 0))
            return 0 if result["choice"] in NEXT else 1
        if a.what == "rule":
            x = load(a.rule)
            show_rule(x, rule(x))
            return 0
        return write_sheet(a) if a.what == "sheet" else read(a)
    except Stop as e:
        print(f"screen: {e}", file=sys.stderr)
    except FileNotFoundError as e:
        print(f"screen: {e.filename} is not there. Check the path and run again.", file=sys.stderr)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"screen: a field is missing or a file has the wrong form ({type(e).__name__}: {e}). Compare your files with "
              "skills/compare/references/files.md, then run again.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
