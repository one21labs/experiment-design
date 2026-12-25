#!/usr/bin/env python3
"""Decision logic of compare.py, on made-up grades. No CLI, no network."""
import json, os, random, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c

DESIGN = {
    "question": "Does B replace A?", "good": ["right"], "bad": ["wrong"], "grades": ["right", "partly", "wrong", "not found"],
    "judges": ["j1", "j2"], "referee": "ref", "sets": {"tuning": "t", "held_out": "h"},
    "comparisons": [{"name": "D1", "base": "A", "new": "B", "claim": "better",
                     "bad_margin": 0.05, "if_shown": "B becomes the default", "if_not_shown": "A stays"}],
    "looks": [{"items": 100, "p": 0.02}, {"items": 160, "p": 0.042}], "groups": 47, "differ": 0.30,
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
    return c.read(d or design(), rows, look)["comparisons"][0]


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
        rows = grades([("not found", "right")] * 11 + [("right", "not found")] * 3 + [("right", "right")] * 86, groups=100)
        p = one(rows)["p"]
        self.assertTrue(0.02 < p < 0.10, p)
        d = design(looks=[{"items": 100, "p": 0.02}, {"items": 160, "p": 0.10}])
        self.assertEqual(one(rows, d, look=1)["verdict"], "NOT PROVEN")
        self.assertEqual(one(rows, d, look=2)["verdict"], "BETTER")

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
        r = one(grades([("not found", "right")] * 40 + [("right", "right")] * 60))
        self.assertGreater(r["grades_to_undo"], 3)
        self.assertLess(r["grades_to_undo"], 40)
        self.assertGreater(r["sample_for_a_person"], 0)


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
            d, g = Path(t, "design.json"), Path(t, "grades.jsonl")
            d.write_text(json.dumps(design()), encoding="utf-8")
            rows = grades([("not found", "right")] * 40 + [("right", "right")] * 60)
            g.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

            def run(*a):
                return subprocess.run([sys.executable, str(Path(__file__).with_name("compare.py")), *map(str, a)],
                                      capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})
            r = run("read", d, g, "--look", 2)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("B becomes the default", r.stdout)
            r = run("read", d, Path(t, "none.jsonl"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("none.jsonl", r.stderr)


if __name__ == "__main__":
    unittest.main()
