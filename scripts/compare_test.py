#!/usr/bin/env python3
"""Decision logic of compare.py, on made-up grades. No CLI, no network."""
import contextlib, io, json, os, random, subprocess, sys, tempfile, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c

# bad_margin 0.06: 100 items in 20 groups cannot prove less (no bad answer more in any of them still allows 5.7 points).
DESIGN = {
    "question": "Does B replace A?", "good": ["right"], "bad": ["wrong"], "grades": ["right", "partly", "wrong", "not found"],
    "judges": ["j1", "j2"], "referee": "ref", "sets": {"tuning": "t", "held_out": "h"},
    "comparisons": [{"name": "D1", "base": "A", "new": "B", "claim": "better",
                     "bad_margin": 0.06, "if_shown": "B becomes the default", "if_not_shown": "A stays"}],
    "looks": [{"items": 100, "p": 0.02}, {"items": 160, "p": 0.042}], "groups": 47, "differ": 0.30, "bad_differ": 0.10,
    "smallest_useful": 0.15,
}


def design(**kw):
    d = json.loads(json.dumps(DESIGN))
    d.update(kw)
    return d


def claim(**kw):
    d = design()
    d["comparisons"][0].update(kw)
    return d


def grades(per_item, groups=20, judges=("j1", "j2")):
    """per_item: list of (grade of A, grade of B); every judge gives the same grade."""
    return [{"item": f"q{i}", "group": f"g{i % groups}", "version": v, "judge": j, "grade": g}
            for i, pair in enumerate(per_item) for v, g in zip("AB", pair) for j in judges]


def one(rows, d=None, look=2):
    """The reading of a complete look: the design plans as many items as the rows hold."""
    d = d or design()
    d["looks"][look - 1]["items"] = len({r["item"] for r in rows})
    return c.read(d, rows, look)["comparisons"][0]


GAIN = [("not found", "right")] * 40 + [("right", "right")] * 60
PLANTS = [{"item": f"p{i}", "truth": "good" if i < 24 else "not good" if i < 36 else "bad"} for i in range(48)]


def plant_marks(judge, slips=(), plants=PLANTS):
    """One judge's grades of the planted answers; `slips` are the plants it got wrong (a good one refused, a faulty one let through)."""
    return [{"item": p["item"], "judge": judge,
             "grade": ("partly" if p["item"] in slips else "right") if p["truth"] == "good" else
                      "right" if p["item"] in slips else "wrong" if p["truth"] == "bad" else "partly"} for p in plants]


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false",
                    *args], check=True, capture_output=True)


def write(path, rows):
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    return path


def frozen_test(folder, d=None, rows=None, judges=("j1", "j2")):
    """A test as it should be kept: the design committed first, the grades committed after it, the judges' planted answers beside them."""
    git(folder, "init", "-q")
    path = Path(folder, "design.json")
    path.write_text(json.dumps(d or design()), encoding="utf-8")
    git(folder, "add", "design.json")
    git(folder, "commit", "-q", "-m", "design")
    g = write(Path(folder, "grades.jsonl"), rows or grades(GAIN))
    git(folder, "add", "grades.jsonl")
    git(folder, "commit", "-q", "-m", "grades")
    return (path, g, write(Path(folder, "plants.jsonl"), PLANTS),
            write(Path(folder, "plant-grades.jsonl"), [m for j in judges for m in plant_marks(j)]))


def run(*args):
    return subprocess.run([sys.executable, str(Path(__file__).with_name("compare.py")), *map(str, args)],
                          capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})


class Verdict(unittest.TestCase):
    def test_a_large_gain_is_better(self):
        r = one(grades([("not found", "right")] * 40 + [("right", "right")] * 60))
        self.assertEqual(r["verdict"], "BETTER")
        self.assertAlmostEqual(r["difference"], 0.40)
        self.assertLess(r["low"], 0.40)
        self.assertGreater(r["high"], 0.40)

    def test_a_large_loss_is_worse(self):
        self.assertEqual(one(grades([("right", "not found")] * 40 + [("right", "right")] * 60))["verdict"], "WORSE")

    def test_a_small_gain_is_not_proven_and_is_not_called_no_difference(self):
        r = one(grades([("not found", "right")] * 5 + [("right", "not found")] * 3 + [("right", "right")] * 92))
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertIn("not the same as no difference", r["why"])

    def test_the_first_look_needs_its_own_stricter_limit(self):
        rows = grades([("not found", "right")] * 12 + [("right", "not found")] * 3 + [("right", "right")] * 85, groups=100)
        p = one(rows)["p"]
        self.assertTrue(0.02 < p < 0.042, p)
        self.assertEqual(one(rows, look=1)["verdict"], "NOT PROVEN")
        self.assertEqual(one(rows, look=2)["verdict"], "BETTER")

    def test_better_but_more_errors_is_not_better(self):
        r = one(grades([("not found", "right")] * 40 + [("not found", "wrong")] * 15 + [("right", "right")] * 45))
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertIn("wrong", r["why"])

    def test_a_group_counts_once_however_many_items_it_holds(self):
        many = grades([("not found", "right")] * 12 + [("right", "right")] * 88, groups=100)
        few = [dict(r, group="g0") if int(r["item"][1:]) < 12 else r for r in many]
        self.assertEqual(one(many)["verdict"], "BETTER")
        self.assertEqual(one(few)["verdict"], "NOT PROVEN")

    def test_no_worse_needs_the_whole_interval_inside_the_margin(self):
        d = claim(claim="no worse", margin=0.10)
        near = grades([("right", "not found")] * 2 + [("not found", "right")] * 2 + [("right", "right")] * 156, groups=47)
        self.assertEqual(one(near, d)["verdict"], "NO WORSE")
        r = one(grades([("right", "not found")] * 16 + [("not found", "right")] * 12 + [("right", "right")] * 32), d)
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertIn("not the same as worse", r["why"])

    def test_no_difference_at_all_still_has_a_limit(self):
        r = one(grades([("right", "right")] * 60), claim(claim="no worse", margin=0.02))
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertGreater(r["high"], 0.04)


class Doubt(unittest.TestCase):
    def split(self, n):
        rows = grades([("not found", "right")] * 40 + [("right", "right")] * 60)
        return [dict(r, grade="partly") if r["version"] == "B" and r["judge"] == "j2" and int(r["item"][1:]) < n else r
                for r in rows]

    def test_few_split_grades_leave_the_verdict_standing(self):
        r = one(self.split(5))
        self.assertEqual((r["verdict"], r["doubtful"], r["holds_in_worst_case"]), ("BETTER", 5, True))

    def test_many_split_grades_are_named_for_a_person(self):
        r = one(self.split(36))
        self.assertFalse(r["holds_in_worst_case"])
        self.assertIn(("q0", "B"), r["ask_a_person_about"])

    def test_the_referee_settles_a_split_grade(self):
        rows = self.split(40) + [{"item": f"q{i}", "group": f"g{i % 20}", "version": "B", "judge": "ref", "grade": "right"}
                                 for i in range(40)]
        self.assertAlmostEqual(one(rows)["difference"], 0.40)

    def test_it_says_how_many_wrong_grades_would_undo_the_result(self):
        good, bad = one(grades([("not found", "right")] * 40 + [("right", "right")] * 60))["undo"]
        self.assertTrue(15 < good["grades"] < 40, good)
        self.assertLess(bad["grades"], 6)  # the gain is huge, but a few unseen wrong answers break the limit on them
        self.assertLess(len(good["draw"]), 25)

    def test_a_split_is_a_doubt_between_the_grades_given_and_a_flag_leaves_all_open(self):
        rows = self.split(5)
        self.assertTrue(one(rows)["holds_in_worst_case"])  # right or partly: never wrong
        flagged = [dict(r, flag=True) if r["grade"] == "partly" else r for r in rows]
        self.assertFalse(one(flagged)["holds_in_worst_case"])  # five wrong ones would break the limit


class Refusals(unittest.TestCase):
    def test_a_missing_answer_stops_the_reading(self):
        rows = [r for r in grades([("right", "right")] * 30) if not (r["item"] == "q3" and r["version"] == "B")]
        with self.assertRaises(c.Stop) as e:
            c.read(design(), rows, 2)
        self.assertIn("q3", str(e.exception))

    def test_an_unknown_grade_judge_or_a_double_grade_stops_the_reading(self):
        rows = grades([("right", "right")] * 30)
        for bad in (rows + [rows[0]], [dict(rows[0], judge="x")] + rows[1:], [dict(rows[0], grade="Right!")] + rows[1:]):
            with self.assertRaises(c.Stop):
                c.read(design(), bad, 2)

    def test_two_comparisons_are_corrected_together(self):
        d = design()
        d["comparisons"].append(dict(d["comparisons"][0], name="D9", new="C"))
        rows = grades([("not found", "right")] * 40 + [("right", "right")] * 60)
        rows += [dict(r, version="C") for r in rows if r["version"] == "A"]
        a, b = c.read(d, rows, 2)["comparisons"]
        self.assertGreater(b["p_corrected"], 0.9)
        self.assertGreater(a["p_corrected"], a["p"])


class Judges(unittest.TestCase):
    plants = [{"item": f"p{i}", "truth": "good" if i < 24 else "not good"} for i in range(48)]

    def marks(self, slips):
        return [{"item": p["item"], "judge": "j1",
                 "grade": "right" if (p["truth"] == "good") != (p["item"] in slips) else "partly"} for p in self.plants]

    def test_a_careful_judge_passes_and_a_lenient_one_fails(self):
        self.assertTrue(c.judge_check(design(), self.plants, self.marks({"p1", "p30"}))["j1"]["passed"])
        r = c.judge_check(design(), self.plants, self.marks({"p30", "p31", "p32", "p33"}))["j1"]
        self.assertFalse(r["passed"])
        self.assertEqual(r["faults_missed"], ["p30", "p31", "p32", "p33"])

    def test_an_ungraded_plant_fails_the_judge(self):
        self.assertFalse(c.judge_check(design(), self.plants, self.marks(set())[1:])["j1"]["passed"])


class Plan(unittest.TestCase):
    def test_a_design_needs_what_each_outcome_leads_to(self):
        d = design()
        d["comparisons"][0].pop("if_not_shown")
        with self.assertRaises(c.Stop) as e:
            c.plan(d, runs=50)
        self.assertIn("if_not_shown", str(e.exception))

    def test_the_same_action_either_way_is_refused(self):
        with self.assertRaises(c.Stop):
            c.plan(claim(if_not_shown="B becomes the default"), runs=50)

    def test_no_worse_needs_a_margin_and_one_set_cannot_serve_twice(self):
        for d in (claim(claim="no worse"), design(sets={"tuning": "x", "held_out": "x"})):
            with self.assertRaises(c.Stop):
                c.plan(d, runs=50)

    def test_chances_rise_with_the_gain_and_false_alarms_stay_near_5_percent(self):
        r = c.plan(design(), runs=2000)
        found = [x["found"] for x in r["chances"] if x["alike"] == 0]
        self.assertEqual(found, sorted(found))
        self.assertGreater(found[-1], 0.9)
        self.assertLess(r["false_alarms"], 0.065)

    def test_careless_early_looks_are_refused(self):
        with self.assertRaises(c.Stop) as e:
            c.plan(design(looks=[{"items": n, "p": 0.05} for n in (40, 80, 120, 160)]), runs=2000)
        self.assertIn("false alarms", str(e.exception))

    def test_a_test_too_small_for_its_purpose_is_named(self):
        self.assertFalse(c.plan(design(looks=[{"items": 40, "p": 0.05}], groups=19), runs=1000)["large_enough"])


class Coverage(unittest.TestCase):
    def test_the_interval_holds_the_truth_about_95_times_in_100(self):
        rng, inside = random.Random(3), 0
        for _ in range(400):
            shift = [rng.gauss(0, 0.25) for _ in range(30)]
            per = [[0.1 + s + rng.choice((-0.5, 0, 0.5)) for _ in range(4)] for s in shift]
            _, low, high = c.interval(per)
            inside += low <= 0.1 <= high
        self.assertGreater(inside / 400, 0.92)
        self.assertLess(inside / 400, 0.98)


class CommandLine(unittest.TestCase):
    def test_it_reads_files_and_says_what_to_do_next(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, plants, marks = frozen_test(t)
            checked = ("--plants", plants, marks)
            r = run("read", d, g, "--look", 1, *checked)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("B becomes the default", r.stdout)
            r = run("read", d, Path(t, "none.jsonl"), "--look", 1, *checked)
            self.assertEqual(r.returncode, 2)
            self.assertIn("none.jsonl", r.stderr)
            r = run("read", d, g, *checked)  # two looks, and none named: the looser limit must not be taken in silence
            self.assertEqual(r.returncode, 2)
            self.assertIn("--look", r.stderr)
            g.write_text(g.read_text(encoding="utf-8"), encoding="utf-8-sig")  # as Windows PowerShell 5.1 writes it
            self.assertEqual(run("read", d, g, "--look", 1, *checked).returncode, 0)
            for odd in ("", '{"item": "q1"}\n'):
                g.write_text(odd, encoding="utf-8")
                r = run("read", d, g, "--look", 1, *checked)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn("Traceback", r.stderr)


class AfterReview(unittest.TestCase):
    """Faults a separate reviewer found in the first version."""

    def test_a_person_settles_a_doubtful_grade_for_good(self):
        rows = Doubt().split(36)
        self.assertEqual(one(rows)["doubtful"], 36)
        rows += [{"item": f"q{i}", "group": f"g{i % 20}", "version": "B", "judge": "person", "grade": "right"} for i in range(36)]
        r = one(rows)
        self.assertEqual((r["doubtful"], r["verdict"], r["holds_in_worst_case"]), (0, "BETTER", True))

    def test_no_worse_takes_the_limit_of_its_look(self):
        rows = grades([("right", "not found")] * 9 + [("not found", "right")] * 6 + [("right", "right")] * 145, groups=160)
        d = claim(claim="no worse", margin=0.069)
        strict, loose = one(rows, d, look=1), one(rows, d, look=2)
        self.assertLess(strict["low"], loose["low"])
        self.assertEqual((strict["verdict"], loose["verdict"]), ("NOT PROVEN", "NO WORSE"))

    def test_a_small_sure_loss_inside_the_margin_is_no_worse(self):
        rows = grades([("right", "not found")] * 6 + [("right", "right")] * 154, groups=160)
        r = one(rows, claim(claim="no worse", margin=0.10))
        self.assertLess(r["high"], 0)
        self.assertEqual(r["verdict"], "NO WORSE")
        self.assertIn("inside the margin", r["why"])

    def test_the_t_values_are_right(self):
        for p, df, want in ((0.05, 4, 2.776), (0.05, 30, 2.042), (0.02, 10, 2.764), (0.01, 1, 63.657), (0.042, 46, 2.093)):
            self.assertAlmostEqual(c.t_value(p, df), want, delta=want * 0.002)

    def test_shares_given_as_percent_are_refused(self):
        for d in (claim(bad_margin=5), claim(claim="no worse", margin=10), design(differ=30), design(looks=[{"items": 100, "p": 5}])):
            with self.assertRaises(c.Stop) as e:
                c.check(d)
            self.assertIn("between 0 and 1", str(e.exception))

    def test_a_limit_on_bad_answers_needs_a_list_and_is_in_the_plan(self):
        with self.assertRaises(c.Stop):
            c.check(design(bad=[]))
        d = design()
        d.pop("bad_differ")
        with self.assertRaises(c.Stop):
            c.check(d)
        r = c.plan(design(), runs=300)["bad_limit"][0]
        self.assertTrue(0.3 < r["passes_if_unchanged"] < 0.7, r)

    def test_too_few_groups_for_the_limit_are_refused(self):
        with self.assertRaises(c.Stop) as e:
            c.plan(design(groups=6, looks=[{"items": 60, "p": 0.02}]), runs=50)
        self.assertIn("groups", str(e.exception))

    def test_one_group_that_dominates_is_named(self):
        rows = grades([("not found", "right")] * 40 + [("right", "right")] * 60)
        rows = [dict(r, group="big") if int(r["item"][1:]) >= 40 else r for r in rows]
        self.assertTrue(any("big" in n for n in c.read(design(), rows, 2)["notes"]))

    def test_the_sample_for_a_person_is_drawn_and_is_the_smallest_that_works(self):
        self.assertEqual(c.sample_size(50, 1), 48)  # without putting back: 1 wrong among 50
        self.assertEqual(c.sample_size(100, 50), 5)
        for u in one(grades([("not found", "right")] * 40 + [("right", "right")] * 60))["undo"]:
            self.assertEqual(len(u["draw"]), c.sample_size(u["of"], u["grades"]))
            self.assertEqual(len(set(u["draw"])), len(u["draw"]))

    def test_an_interval_without_zero_is_not_called_anything_from(self):
        rows = grades([("not found", "right")] * 30 + [("right", "right")] * 70, groups=5)
        r = one(rows)
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertIn("hint", r["why"])

    def test_five_thousand_items_are_read_in_seconds(self):
        start = time.time()
        r = one(grades([("not found", "right")] * 600 + [("right", "not found")] * 200 + [("right", "right")] * 4200, groups=1000))
        self.assertEqual(r["verdict"], "BETTER")
        self.assertLess(time.time() - start, 20)



class SecondReview(unittest.TestCase):
    """Faults a statistical review of 24 Dec 2026 found by simulating the tool against known truths."""

    def test_plan_counts_power_with_the_exact_p_that_read_uses(self):
        # 47 groups, looks at 100 and 160, versions differ on 20 %, items of a group alike: the exact p proves a gain of 10 points
        # in about 57 % of cases. A normal approximation in its place said 66 %, and so called tests large enough that were not.
        found, _ = c.simulate(design(differ=0.20), 0.10, 0.15, 1500, random.Random(5))
        self.assertLess(found, 0.62)
        self.assertGreater(found, 0.50)

    def test_a_group_with_exactly_a_quarter_of_the_items_is_warned_about(self):
        rows = [{"item": f"q{i}", "group": "big" if i < 10 else f"g{i}", "version": v, "judge": j, "grade": "right"}
                for i in range(40) for v in "AB" for j in ("j1", "j2")]
        notes = " ".join(c.read(design(looks=[{"items": 40, "p": 0.05}]), rows, 1)["notes"])
        self.assertIn("too narrow", notes)



class OutsideReview(unittest.TestCase):
    """Faults a review by a model of another maker (GPT-6.3, 24 Dec 2026) found by reading; each was reproduced before the fix."""

    def no_worse(self, margin, **kw):
        return claim(claim="no worse", margin=margin, **kw)

    def test_two_losses_in_a_hundred_do_not_prove_a_loss_under_six_points(self):
        # 2 losses and 98 ties among unrelated items: a true loss of 7 points gives this or better in 2.5 % of cases
        rows = grades([("right", "not found")] * 2 + [("right", "right")] * 98, groups=100)
        d = self.no_worse(0.06, bad_margin=0.5)
        d["looks"] = [{"items": 100, "p": 0.05}]
        r = c.read(d, rows, 1)["comparisons"][0]
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertLess(r["low"], -0.069)

    def test_a_loss_as_large_as_the_margin_rarely_passes_as_no_worse_when_few_answers_differ(self):
        rng, passed, runs = random.Random(11), 0, 1500
        for _ in range(runs):
            groups = [[] for _ in range(47)]
            for i in range(160):
                groups[i % 47].append(-1.0 if rng.random() < 0.05 else 0.0)
            passed += c.interval(groups)[1] > -0.05
        self.assertLess(passed / runs, 0.04)  # was 9 to 11 %

    def test_the_interval_is_unchanged_where_many_answers_differ(self):
        rng = random.Random(4)
        groups = [[rng.choice((1.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 1.0)) for _ in range(6)] for _ in range(60)]
        n, g = 360, 60
        mean = sum(map(sum, groups)) / n
        spread = sum((sum(v) - mean * len(v)) ** 2 for v in groups)
        half = c.t_value(0.05, g - 1) * (g / (g - 1) * spread) ** 0.5 / n
        got = c.interval(groups)
        self.assertAlmostEqual(got[1], mean - half, places=9)
        self.assertAlmostEqual(got[2], mean + half, places=9)

    def test_fewer_items_than_planned_cannot_show_a_claim(self):
        rows = grades([("not found", "right")] * 6, groups=6)
        d = design(looks=[{"items": 100, "p": 0.05}])
        d["comparisons"][0].pop("bad_margin")
        r = c.read(d, rows, 1)["comparisons"][0]
        self.assertEqual(r["verdict"], "NOT PROVEN")
        self.assertIn("6 of the 100", r["why"])

    def test_a_judge_named_in_the_design_but_never_checked_fails(self):
        plants = [{"item": f"p{i}", "truth": "good" if i < 24 else "not good"} for i in range(48)]
        marks = [{"item": p["item"], "judge": "j1", "grade": "right" if p["truth"] == "good" else "partly"} for p in plants]
        result = c.judge_check(design(), plants, marks)
        self.assertTrue(result["j1"]["passed"])
        self.assertFalse(result["j2"]["passed"])
        self.assertEqual(len(result["j2"]["ungraded"]), 48)

    def test_two_comparisons_with_one_name_are_refused(self):
        d = design()
        d["comparisons"].append(dict(d["comparisons"][0], base="B", new="C"))
        with self.assertRaises(c.Stop) as e:
            c.plan(d, runs=50)
        self.assertIn("name", str(e.exception))

    def test_plan_does_not_promise_no_worse_where_the_interval_cannot_get_that_narrow(self):
        # 20 unrelated items that hardly ever differ: seeing no difference at all still allows a loss of 17 points
        d = self.no_worse(0.05, bad_margin=None)
        d["comparisons"][0].pop("bad_margin")
        d.update(looks=[{"items": 20, "p": 0.05}], groups=20, differ=0.01, smallest_useful=0.005)
        r = c.plan(d, runs=300)
        self.assertLess(max(x["passes_if_equal"] for x in r["no_worse"]), 0.05)  # the formula said 61 %


    # --- found by Grok 4.7 the same night, reproduced before the fix

    def test_items_that_share_groups_prove_less_when_no_answer_differs(self):
        same = [("right", "right")] * 160
        d = self.no_worse(0.03)
        d["comparisons"][0].pop("bad_margin")
        d["looks"] = [{"items": 160, "p": 0.05}]
        alone = c.read(d, grades(same, groups=160), 1)["comparisons"][0]
        shared = c.read(d, grades(same, groups=40), 1)["comparisons"][0]
        self.assertEqual(alone["verdict"], "NO WORSE")       # 160 unrelated items: a loss of 2.3 points at most
        self.assertEqual(shared["verdict"], "NOT PROVEN")    # 4 in each of 40 groups count as 110: 3.3 points
        self.assertAlmostEqual(shared["low"], -(1 - 0.025 ** (1 / (160 / 1.45))), places=6)

    def test_plan_does_not_count_a_proven_loss_as_a_proven_gain(self):
        found, _ = c.simulate(design(), -0.15, 0.0, 300, random.Random(2))
        self.assertLess(found, 0.02)


class FirstUse(unittest.TestCase):
    """The first real test (24 Dec 2026): the tool printed its warnings, the report left them out, and nothing checked the freeze
    or the judges. The verdict now carries its own limits, and a reading that skipped a safeguard cannot pass for a result."""

    def test_a_verdict_that_doubtful_grades_could_change_says_so_and_names_no_action(self):
        r = one(Doubt().split(36))
        self.assertEqual(r["says"], "BETTER, NOT FIRM")
        self.assertFalse(r["firm"])
        self.assertNotIn("B becomes the default", r["next"])
        self.assertIn("person", r["next"])

    def test_a_first_look_that_is_not_firm_sends_on_to_the_second_and_needs_both(self):
        r = one(Doubt().split(36), look=1)
        self.assertEqual(r["says"], "BETTER, NOT FIRM")
        self.assertIn("look 2", r["next"])
        self.assertIn("both", r["next"])

    def test_a_verdict_that_many_unchecked_grades_carry_rests_on_the_judges(self):
        r = one(grades(GAIN))
        self.assertEqual((r["says"], r["firm"], r["next"]), ("BETTER, RESTS ON THE JUDGES", True, "B becomes the default"))
        by_program = one(grades(GAIN, judges=("program",)), design(judges=["program"]))
        self.assertEqual(by_program["says"], "BETTER")

    def test_a_trial_reading_marks_every_verdict_and_names_no_action(self):
        r = c.read(design(), grades(GAIN), 2, trial=["the design is not committed"])["comparisons"][0]
        self.assertTrue(r["says"].endswith("TRIAL ONLY"), r["says"])
        self.assertNotIn("B becomes the default", r["next"])

    def test_plan_is_not_ready_while_a_limit_fails_an_unchanged_version_half_the_time(self):
        r = c.plan(design(), runs=300)
        self.assertEqual((r["large_enough"], r["ready"]), (True, False))
        self.assertTrue(any("D1" in w and "bad answers" in w for w in r["weak_bars"]), r["weak_bars"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            c.show_plan(design(), r)
        self.assertIn("NOT READY", out.getvalue())
        self.assertNotIn("Large enough. Next", out.getvalue())

    def test_plan_is_ready_when_every_bar_can_be_met(self):
        d = design()
        d["comparisons"][0].pop("bad_margin")
        r = c.plan(d, runs=300)
        self.assertEqual((r["ready"], r["weak_bars"]), (True, []))

    def test_fewer_bad_answers_expected_and_written_down_meet_the_limit(self):
        r = c.plan(claim(bad_expected=-0.05), runs=300)
        self.assertEqual((r["ready"], r["weak_bars"]), (True, []))
        self.assertGreater(r["bad_limit"][0]["passes_if_expected"], 0.9)
        with self.assertRaises(c.Stop) as e:
            c.check(claim(bad_expected=0.05))  # more bad answers expected: then the limit is the wrong one
        self.assertIn("bad_expected", str(e.exception))

    def test_a_no_worse_claim_that_equal_versions_would_often_fail_is_a_weak_bar(self):
        d = claim(claim="no worse", margin=0.10)
        d["comparisons"][0].pop("bad_margin")
        r = c.plan(d, runs=300)
        self.assertFalse(r["ready"])
        self.assertTrue(any("no worse" in w for w in r["weak_bars"]), r["weak_bars"])


class Frozen(unittest.TestCase):
    def test_a_design_outside_git_or_not_committed_is_not_frozen(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t, "design.json")
            d.write_text(json.dumps(design()), encoding="utf-8")
            self.assertIn("git", " ".join(c.not_frozen(d, None)))
            git(t, "init", "-q")
            self.assertIn("not committed", " ".join(c.not_frozen(d, None)))
            git(t, "add", "design.json")
            git(t, "commit", "-q", "-m", "design")
            self.assertEqual(c.not_frozen(d, None), [])

    def test_a_design_changed_since_its_commit_is_not_frozen(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, _, _ = frozen_test(t)
            self.assertEqual(c.not_frozen(d, g), [])
            d.write_text(json.dumps(design(smallest_useful=0.05)), encoding="utf-8")
            self.assertIn("changed", " ".join(c.not_frozen(d, g)))

    def test_a_design_committed_again_after_the_grades_is_not_frozen(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, _, _ = frozen_test(t)
            self.assertEqual(c.not_frozen(d, g), [])
            d.write_text(json.dumps(design(smallest_useful=0.05)), encoding="utf-8")
            git(t, "commit", "-q", "-am", "a smaller gain will do")
            self.assertIn("after the grades", " ".join(c.not_frozen(d, g)))

    def test_grades_that_git_does_not_show_to_be_later_than_the_design_are_not_frozen(self):
        # found by an outside review (GPT, 24 Dec 2026): grades left out of git, or committed together with the design, passed
        with tempfile.TemporaryDirectory() as t:
            git(t, "init", "-q")
            d = Path(t, "design.json")
            d.write_text(json.dumps(design()), encoding="utf-8")
            g = write(Path(t, "grades.jsonl"), grades(GAIN))
            git(t, "add", "design.json")
            git(t, "commit", "-q", "-m", "design")
            self.assertIn("grades.jsonl is not committed", " ".join(c.not_frozen(d, g)))
        with tempfile.TemporaryDirectory() as t:
            git(t, "init", "-q")
            d = Path(t, "design.json")
            d.write_text(json.dumps(design()), encoding="utf-8")
            g = write(Path(t, "grades.jsonl"), grades(GAIN))
            git(t, "add", ".")
            git(t, "commit", "-q", "-m", "design and grades at once")
            self.assertIn("same commit", " ".join(c.not_frozen(d, g)))
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as other:
            d, _, _, _ = frozen_test(t)
            _, g, _, _ = frozen_test(other)
            self.assertIn("another repository", " ".join(c.not_frozen(d, g)))


class OutsideReviewOfTheSafeguards(unittest.TestCase):
    """Faults that reviewers of other model families (GPT and Grok, 24 Dec 2026) found in the safeguards themselves."""

    def test_a_version_shown_worse_at_the_first_look_is_not_sent_on_to_the_second(self):
        # Grok: a firm WORSE at look 1 read "go on to look 2", and a later look could then reverse it outside the planned error rate
        r = one(grades([("right", "not found")] * 40 + [("right", "right")] * 60), look=1)
        self.assertEqual((r["verdict"], r["next"]), ("WORSE", design()["comparisons"][0]["if_not_shown"]))

    def test_a_trial_stays_a_trial_when_nothing_is_wrong(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, plants, marks = frozen_test(t)
            r = run("read", d, g, "--look", 1, "--plants", plants, marks, "--trial")
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn("TRIAL ONLY", r.stdout)
            self.assertNotIn("Next: B becomes the default", r.stdout)

    def test_two_comparisons_of_one_name_are_refused(self):
        d = design()
        d["comparisons"].append(dict(d["comparisons"][0], new="C"))
        with self.assertRaises(c.Stop) as e:
            c.check(d)
        self.assertIn("D1", str(e.exception))

    def test_a_look_with_a_limit_above_5_percent_is_refused(self):
        with self.assertRaises(c.Stop) as e:
            c.check(design(looks=[{"items": 100, "p": 0.5}]))
        self.assertIn("0.05", str(e.exception))

    def test_a_reading_at_another_size_than_planned_is_not_a_result(self):
        self.assertEqual(c.off_plan(design(), grades(GAIN), 1), [])
        self.assertIn("160", " ".join(c.off_plan(design(), grades(GAIN), 2)))
        with tempfile.TemporaryDirectory() as t:
            d, g, plants, marks = frozen_test(t)
            r = run("read", d, g, "--look", 2, "--plants", plants, marks)
            self.assertEqual(r.returncode, 2)
            self.assertIn("unplanned look", r.stderr)

    def test_too_few_planted_answers_check_nothing(self):
        rows, few = grades(GAIN), PLANTS[:3] + PLANTS[24:27] + PLANTS[36:39]
        for plants in ([], few):
            marks = plant_marks("j1", plants=plants) + plant_marks("j2", plants=plants) or [{"item": "x", "judge": "j1", "grade": "right"}]
            self.assertIn("at least 12", " ".join(c.unchecked_judges(design(), rows, plants, marks)))

    def test_planted_answers_must_be_well_formed(self):
        rows, marks = grades(GAIN), plant_marks("j1") + plant_marks("j2")
        for plants, bad_marks, word in (
                (PLANTS + [PLANTS[0]], marks, "twice"),
                (PLANTS[:-1] + [{"item": "p47", "truth": "fine"}], marks, "truth"),
                (PLANTS, marks + [marks[0]], "twice"),
                (PLANTS, marks[:-1] + [dict(marks[-1], grade="Wrong!")], "Wrong!")):
            with self.assertRaises(c.Stop) as e:
                c.unchecked_judges(design(), rows, plants, bad_marks)
            self.assertIn(word, str(e.exception))

    def test_fewer_plants_allow_fewer_misses(self):
        plants = PLANTS[:12] + PLANTS[24:36]
        d = claim()
        d["comparisons"][0].pop("bad_margin")
        self.assertTrue(c.judge_check(d, plants, plant_marks("j1", {"p24"}, plants))["j1"]["passed"])
        self.assertFalse(c.judge_check(d, plants, plant_marks("j1", {"p24", "p25"}, plants))["j1"]["passed"])

    def test_a_judge_who_calls_bad_answers_only_partly_right_fails_a_test_that_limits_bad_answers(self):
        soft = [dict(m, grade="partly") if m["grade"] == "wrong" else m for m in plant_marks("j1")]
        r = c.judge_check(design(), PLANTS, soft)["j1"]
        self.assertFalse(r["passed"])
        self.assertEqual(len(r["bad_not_called_bad"]), 12)
        no_bad = [dict(p, truth="not good") if p["truth"] == "bad" else p for p in PLANTS]
        marks = plant_marks("j1", plants=no_bad) + plant_marks("j2", plants=no_bad)
        self.assertIn('"bad"', " ".join(c.unchecked_judges(design(), grades(GAIN), no_bad, marks)))
        d = claim()
        d["comparisons"][0].pop("bad_margin")  # no limit on bad answers: then no such plants are needed
        self.assertEqual(c.unchecked_judges(d, grades(GAIN), no_bad, marks), [])

    def test_plan_does_not_promise_a_limit_that_the_least_width_of_the_interval_rules_out(self):
        d = claim(bad_margin=0.02)
        d.update(bad_differ=0.001, looks=[{"items": 100, "p": 0.05}])
        self.assertEqual(c.plan(d, runs=300)["bad_limit"][0]["passes_if_unchanged"], 0)

    def test_a_design_with_only_no_worse_claims_is_not_too_small_for_a_gain_it_never_claims(self):
        d = claim(claim="no worse", margin=0.3)
        d["comparisons"][0].pop("bad_margin")
        d.update(looks=[{"items": 40, "p": 0.05}], groups=19)
        r = c.plan(d, runs=300)
        self.assertEqual((r["large_enough"], r["ready"], r["chances"]), (True, True, []))


class JudgesAtReading(unittest.TestCase):
    rows = grades(GAIN)

    def test_judges_without_planted_answers_or_who_failed_them_are_named(self):
        self.assertIn("--plants", " ".join(c.unchecked_judges(design(), self.rows, None, None)))
        both = plant_marks("j1") + plant_marks("j2")
        self.assertEqual(c.unchecked_judges(design(), self.rows, PLANTS, both), [])
        self.assertIn("j2 graded none", " ".join(c.unchecked_judges(design(), self.rows, PLANTS, plant_marks("j1"))))
        lenient = plant_marks("j1") + plant_marks("j2", {"p30", "p31", "p32", "p33"})
        problems = c.unchecked_judges(design(), self.rows, PLANTS, lenient)
        self.assertEqual(len(problems), 1)
        self.assertIn("j2 FAILED", problems[0])

    def test_a_referee_who_graded_needs_planted_answers_too(self):
        rows = self.rows + [{"item": "q0", "group": "g0", "version": "B", "judge": "ref", "grade": "right"}]
        both = plant_marks("j1") + plant_marks("j2")
        self.assertIn("ref graded none", " ".join(c.unchecked_judges(design(), rows, PLANTS, both)))

    def test_a_program_and_a_person_need_none(self):
        rows = grades(GAIN, judges=("program",)) + [{"item": "q0", "group": "g0", "version": "B", "judge": "person", "grade": "right"}]
        self.assertEqual(c.unchecked_judges(design(judges=["program"]), rows, None, None), [])


class SafeguardsAtTheCommandLine(unittest.TestCase):
    def test_read_refuses_a_design_that_is_not_frozen_and_judges_that_were_not_checked(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t, "design.json")
            d.write_text(json.dumps(design()), encoding="utf-8")
            g = write(Path(t, "grades.jsonl"), grades(GAIN))
            r = run("read", d, g, "--look", 1)
            self.assertEqual(r.returncode, 2)
            self.assertEqual(r.stdout, "")  # no verdict to copy into a report
            for word in ("git", "--plants", "--trial"):
                self.assertIn(word, r.stderr)

    def test_a_trial_shows_the_numbers_and_cannot_pass_for_a_result(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t, "design.json")
            d.write_text(json.dumps(design()), encoding="utf-8")
            g = write(Path(t, "grades.jsonl"), grades(GAIN))
            r = run("read", d, g, "--look", 1, "--trial")
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn("D1: B against A: BETTER, RESTS ON THE JUDGES, TRIAL ONLY", r.stdout)
            self.assertIn("--plants", r.stdout)
            self.assertNotIn("Next: B becomes the default", r.stdout)

    def test_a_frozen_design_and_checked_judges_give_a_result_and_a_failed_judge_does_not(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, plants, marks = frozen_test(t)
            r = run("read", d, g, "--look", 1, "--plants", plants, marks)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("D1: B against A: BETTER, RESTS ON THE JUDGES:", r.stdout)
            self.assertNotIn("TRIAL", r.stdout)
            self.assertIn("48 planted answers", r.stdout)
            write(marks, plant_marks("j1") + plant_marks("j2", {"p30", "p31", "p32", "p33"}))
            r = run("read", d, g, "--look", 1, "--plants", plants, marks)
            self.assertEqual(r.returncode, 2)
            self.assertIn("j2 FAILED", r.stderr)

    def test_a_verdict_that_is_not_firm_ends_with_exit_1(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, plants, marks = frozen_test(t, rows=Doubt().split(36))
            r = run("read", d, g, "--look", 1, "--plants", plants, marks)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn("BETTER, NOT FIRM", r.stdout)
            # found by the skill's own test runs (24 Dec 2026): the list was cut at 12, and nothing said on which side the doubt lay
            self.assertIn("36 on B, 0 on A", r.stdout)
            for item in ("q0 B", "q13 B", "q35 B"):
                self.assertIn(item, r.stdout)


GATES = {
    "goal": {"decision": "which is the default", "would_change": "a gain of 15 points", "confirmed": "yes, the default"},
    "known": {"searched": ["earlier results"], "found": "nothing on this", "open": "whether B is better"},
    "pilot": {"items": 3, "saw": "whole replies"}, "usage": {"per_answer": 2000, "per_grade": 500, "limit": 2_000_000},
}


class GatesAtThePlan(unittest.TestCase):
    def plan(self, **kw):
        d = design(looks=[{"items": 160, "p": 0.05}], **kw)
        d["comparisons"][0].pop("bad_margin")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "design.json")
            f.write_text(json.dumps(d), encoding="utf-8")
            return run("plan", f)

    def test_a_design_with_its_gates_is_ready(self):
        r = self.plan(**GATES)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("320 answers x 2,000 + 736 grades x 500 = about 1,008,000 tokens", r.stdout)  # 2 judges, 320 answers and 48 plants
        self.assertIn("freeze this file", r.stdout)

    def test_a_design_without_them_is_not_ready_but_its_sizes_are_shown(self):
        r = self.plan()
        self.assertEqual(r.returncode, 1)
        for word in ("Chance of proving", "NOT READY", "Clear?", "Known?", "Works?", "Worth it?"):
            self.assertIn(word, r.stdout)
        self.assertNotIn("freeze this file", r.stdout)

    def test_a_version_in_two_comparisons_is_counted_once_and_a_program_costs_no_grade(self):
        second = {"name": "D2", "base": "B", "new": "C", "claim": "better", "if_shown": "C", "if_not_shown": "B"}
        d = design(judges=["program"])
        d["comparisons"].append(second)
        self.assertEqual(c.amount(d), (480, 0))

    def test_a_large_test_with_one_look_is_told_of_the_second(self):
        r = self.plan(**{**GATES, "usage": {"per_answer": 20000, "per_grade": 500, "limit": 9_000_000},
                         "review": {"by": "another model", "found": "nothing", "changed": "nothing"}})
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("two looks", r.stdout)

    def test_read_does_not_ask_for_them(self):
        with tempfile.TemporaryDirectory() as t:
            d, g, plants, marks = frozen_test(t)
            self.assertNotIn("goal", json.loads(Path(d).read_text(encoding="utf-8")))
            self.assertEqual(run("read", d, g, "--look", 1, "--plants", plants, marks).returncode, 0)


if __name__ == "__main__":
    unittest.main()
