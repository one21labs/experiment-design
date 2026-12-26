#!/usr/bin/env python3
"""mark.py on made-up answers with a known truth. No network."""
import contextlib
import io
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c
import mark as m


def design(**kw):
    d = {"question": "Is it right on 90 % of questions?", "grades": ["right", "wrong"], "good": ["right"], "judges": ["program"], "version": "assistant",
         "mark": 0.9, "expected": 0.96, "items": 240, "groups": 60, "sets": {"tuning": "t", "held_out": "h"},
         "if_reached": "ship it", "if_not": "work on the largest cause of misses", "goal": "Ship or not; the user said so.", "known": "Nothing found.",
         "usage": {"per_answer": 0, "free_because": "made up"}}
    d.update(kw)
    return d


def groups_of(rng, n, g, rate, alike):
    """Items in g groups; `alike` is the share of the spread that belongs to the group (beta-binomial)."""
    out = []
    for i in range(g):
        size = n // g + (i < n % g)
        p = rng.betavariate(rate * (1 / alike - 1), (1 - rate) * (1 / alike - 1)) if alike else rate
        out.append([float(rng.random() < p) for _ in range(size)])
    return out


class Limits(unittest.TestCase):
    def test_the_limits_for_unrelated_items_are_the_exact_ones(self):
        share, low, high = m.limits([[1.0]] * 90 + [[0.0]] * 10)
        self.assertAlmostEqual(share, 0.9)
        self.assertAlmostEqual(low, 0.8238, delta=0.004)   # Clopper-Pearson for 90 of 100: 0.8238 to 0.9510
        self.assertAlmostEqual(high, 0.9510, delta=0.004)

    def test_all_right_is_not_proof_of_perfect(self):
        share, low, high = m.limits([[1.0]] * 40)
        self.assertEqual((share, high), (1.0, 1.0))
        self.assertAlmostEqual(low, 0.912, delta=0.002)

    def test_items_that_share_a_source_count_for_less(self):
        alone = m.limits([[1.0]] * 90 + [[0.0]] * 10)
        shared = m.limits([[1.0] * 10] * 9 + [[0.0] * 10])
        self.assertLess(shared[1], alone[1] - 0.1)

    def test_a_version_exactly_at_the_mark_or_below_rarely_reaches_it(self):
        rng, tests = random.Random(8), 1500
        for rate in (0.9, 0.97):
            for n, g, alike in ((240, 240, 0), (240, 60, 0.15), (200, 25, 0.15), (120, 30, 0.3)):
                false = sum(m.verdict(groups_of(rng, n, g, rate, alike), rate)["verdict"] == "REACHES THE MARK" for _ in range(tests)) / tests
                self.assertLessEqual(false, 0.035, (rate, n, g, alike))

    def test_a_version_at_the_mark_is_rarely_said_to_miss_it(self):
        rng, tests = random.Random(9), 1500
        for n, g, alike in ((240, 240, 0), (240, 60, 0.15), (200, 25, 0.15)):
            false = sum(m.verdict(groups_of(rng, n, g, 0.9, alike), 0.9)["verdict"] == "MISSES THE MARK" for _ in range(tests)) / tests
            self.assertLessEqual(false, 0.035, (n, g, alike))


class Planning(unittest.TestCase):
    def test_the_chance_it_names_is_the_chance_there_is(self):
        rng, tests = random.Random(10), 1500
        said = m.chance(240, 240, 0.9, 0.96, 0.0)
        seen = sum(m.verdict(groups_of(rng, 240, 240, 0.96, 0), 0.9)["verdict"] == "REACHES THE MARK" for _ in range(tests)) / tests
        self.assertAlmostEqual(said, seen, delta=0.05)

    def test_a_version_just_above_the_mark_needs_many_more_items(self):
        self.assertLess(m.items_needed(0.9, 0.98), 120)
        self.assertGreater(m.items_needed(0.9, 0.92), 1000)

    def test_what_cannot_be_planned_is_refused(self):
        for bad in ({"mark": 90}, {"expected": 0.9}, {"if_not": "ship it"}, {"version": None}, {"groups": 5}, {"groups": 300}):
            with self.assertRaises(c.Stop, msg=bad):
                m.check(design(**bad))


class CommandLine(unittest.TestCase):
    def run_it(self, *args):
        said, wrong = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(wrong):
            code = m.main([str(a) for a in args])
        return code, said.getvalue(), wrong.getvalue()

    def files(self, folder, wrong=5, **kw):
        t = Path(folder)
        (t / "design.json").write_text(json.dumps(design(**kw)), encoding="utf-8")
        rows = [{"item": f"q{i}", "group": f"g{i % 60}", "version": "assistant", "judge": "program", "grade": "wrong" if i < wrong else "right"}
                for i in range(240)]
        (t / "grades.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
        return t, rows

    def freeze(self, t, *names):
        for args in (["init", "-q"], ["add", *names], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=t, check=True, capture_output=True)

    def test_plan_says_the_chance_and_the_size(self):
        with tempfile.TemporaryDirectory() as d:
            t, _ = self.files(d)
            code, said, _ = self.run_it("plan", t / "design.json")
            self.assertEqual(code, 0, said)
            for word in ("READY", "96", "chance"):
                self.assertIn(word, said)

    def test_plan_is_not_ready_when_too_small_or_when_a_gate_is_open(self):
        with tempfile.TemporaryDirectory() as d:
            t, _ = self.files(d, expected=0.92)
            code, said, _ = self.run_it("plan", t / "design.json")
            self.assertEqual(code, 1)
            self.assertIn("items", said.split("NOT READY")[1])
            t, _ = self.files(d, goal=None)
            self.assertIn("Clear?", self.run_it("plan", t / "design.json")[1])

    def test_read_gives_the_three_verdicts_and_the_action(self):
        for wrong, word, action in ((5, "REACHES THE MARK", "ship it"), (20, "NOT SHOWN", "not the same as missing"), (60, "MISSES THE MARK", "largest cause")):
            with tempfile.TemporaryDirectory() as d:
                t, _ = self.files(d, wrong=wrong)
                self.freeze(t, "design.json")
                self.freeze(t, "grades.jsonl")
                code, said, err = self.run_it("read", t / "design.json", t / "grades.jsonl")
                self.assertEqual(code, 0, err)
                self.assertIn(word, said)
                self.assertIn(action, said)

    def test_not_frozen_or_another_size_gives_no_result(self):
        with tempfile.TemporaryDirectory() as d:
            t, rows = self.files(d)
            code, said, err = self.run_it("read", t / "design.json", t / "grades.jsonl")
            self.assertEqual((code, said), (2, ""))
            self.assertIn("--trial", err)
            (t / "grades.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows[:-1]), encoding="utf-8")
            self.assertIn("239", self.run_it("read", t / "design.json", t / "grades.jsonl")[2])

    def test_doubtful_grades_that_could_change_it_are_named(self):
        with tempfile.TemporaryDirectory() as d:
            t, rows = self.files(d, wrong=9)
            for x in rows[20:40]:
                x["flag"] = "the program could not read the number"
            (t / "grades.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
            said = self.run_it("read", t / "design.json", t / "grades.jsonl", "--trial")[1]
            self.assertIn("NOT FIRM", said)


if __name__ == "__main__":
    unittest.main()
