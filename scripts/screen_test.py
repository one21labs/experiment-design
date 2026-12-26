#!/usr/bin/env python3
"""screen.py on made-up answers with a known truth. No network."""
import contextlib
import io
import json
import random
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare as c
import screen as s

NAMES = ["model", "prompt", "search", "order"]


def design(k=3, items=120, **kw):
    d = {"question": "Which changes help?", "grades": ["right", "wrong"], "good": ["right"], "judges": ["program"], "changes": NAMES[:k],
         "sets": {"tuning": "t", "held_out": "h"}, "items": items, "groups": 40, "differ": 0.3, "smallest_useful": 0.15,
         "goal": "Pick the changes to ship; the user said so.", "known": "Nothing found.",
         "usage": {"per_answer": 0, "free_because": "made up"}}
    d.update(kw)
    return d


def item_list(n, groups=40, unequal=False):
    rng = random.Random(3)
    weights = [1 + 4 * (g % 5 == 0) for g in range(groups)] if unequal else None
    return [{"item": f"q{i}", "group": f"g{rng.choices(range(groups), weights)[0] if unequal else i % groups}"} for i in range(n)]


def answers(sheet, effect, rng, line=0.0, item=1.0, luck=0.6):
    """Grades of a made-up world; effect(mix) moves an answer towards good."""
    rows, ease = [], {}
    for x in sheet:
        ease.setdefault(x["group"], rng.gauss(0, 0.3))
        own = ease[x["group"]] + rng.gauss(0, item)
        for mix in x["mixes"]:
            good = own + effect([ch == "1" for ch in mix]) + rng.gauss(0, luck) > line
            rows.append({"item": x["item"], "group": x["group"], "version": mix, "judge": "program", "grade": "right" if good else "wrong"})
    return rows


def share(effect, k, n=120, tests=150, **kw):
    """How often each change is called HELPS, over many made-up tests."""
    rng, seen, any_of = random.Random(11), Counter(), 0
    for t in range(tests):
        sheet = s.deal(item_list(n, **kw), k, seed=t)
        said = s.effects(design(k, n), sheet, answers(sheet, effect, rng))
        helps = [x["name"] for x in said if x["says"].startswith("HELPS")]
        seen.update(helps)
        any_of += any(h != NAMES[0] for h in helps)
    return {m: seen[m] / tests for m in NAMES[:k]}, any_of / tests


class Dealing(unittest.TestCase):
    def test_each_item_gets_a_mix_and_its_exact_opposite(self):
        for x in s.deal(item_list(40), 4, seed=1):
            a, b = x["mixes"]
            self.assertTrue(len(a) == 4 and all(p != q for p, q in zip(a, b)))

    def test_every_pair_of_mixes_is_used_equally_often(self):
        for k in range(2, 9):
            pairs = 2 ** (k - 1)
            count = Counter(frozenset(x["mixes"]) for x in s.deal(item_list(2 * pairs), k, seed=2))
            self.assertEqual((len(count), set(count.values())), (pairs, {2}), k)

    def test_two_changes_are_on_together_as_often_as_apart(self):
        sheet = s.deal(item_list(64), 5, seed=3)
        for i, j in combinations(range(5), 2):
            self.assertEqual(sum(x["mixes"][0][i] == x["mixes"][0][j] for x in sheet), 32)

    def test_which_mix_comes_first_is_not_always_the_same_kind(self):
        first = Counter(x["mixes"][0][0] for x in s.deal(item_list(64), 3, seed=3))
        self.assertTrue(16 < first["1"] < 48)

    def test_the_same_seed_gives_the_same_list(self):
        self.assertEqual(s.deal(item_list(30), 3, seed=4), s.deal(item_list(30), 3, seed=4))


class WhatItSays(unittest.TestCase):
    def test_nothing_useful_is_rarely_called_helpful(self):
        said, any_of = share(lambda on: 0, 4)
        self.assertLessEqual(max(any_of, max(said.values())), 0.055)

    def test_a_large_change_does_not_rub_off_on_the_others(self):
        said, others = share(lambda on: 1.5 * on[0], 4)
        self.assertGreater(said["model"], 0.95)
        self.assertLessEqual(others, 0.055)

    def test_three_that_work_only_together_do_not_make_a_fourth_look_useful(self):
        self.assertLessEqual(share(lambda on: 2.0 * (on[0] and on[1] and on[2]), 4, n=240, tests=60)[0]["order"], 0.055)

    def test_the_interval_holds_the_truth_with_unequal_groups(self):
        rng, inside, tests = random.Random(5), 0, 150
        big = s.deal(item_list(20000), 3, seed=0)
        truth = s.effects(design(3, 20000), big, answers(big, lambda on: 0.6 * on[0], rng))[0]["difference"]
        for t in range(tests):
            sheet = s.deal(item_list(120, unequal=True), 3, seed=t)
            x = s.effects(design(3, 120), sheet, answers(sheet, lambda on: 0.6 * on[0], rng))[0]
            inside += x["low"] <= truth <= x["high"]
        self.assertGreaterEqual(inside / tests, 0.91)

    def test_a_change_that_hurts_is_called_so_and_left_behind(self):
        sheet = s.deal(item_list(160), 2, seed=1)
        said = s.effects(design(2, 160), sheet, answers(sheet, lambda on: 1.2 * on[0] - 1.2 * on[1], random.Random(2)))
        self.assertEqual([x["says"].split(",")[0] for x in said], ["HELPS", "HURTS"])
        self.assertEqual([x["forward"] for x in said], [True, False])


class Choosing(unittest.TestCase):
    def pick(self, **kw):
        return s.choose({"now": "today", "changes": NAMES[:3], "question": "which", "smallest_useful": 0.15, **kw})

    def test_whether_to_ship_the_lot_is_one_comparison(self):
        r = self.pick(question="whether")
        self.assertEqual(r["choice"], "package")

    def test_changes_that_clash_are_tried_one_at_a_time(self):
        self.assertEqual(self.pick(clash=True)["choice"], "one at a time")

    def test_many_changes_of_which_few_help_are_tried_together(self):
        six = [f"c{i}" for i in range(6)]
        few, most = self.pick(changes=six, helpful="few"), self.pick(changes=six, helpful="most")
        self.assertEqual((few["choice"], few["runner_up"]), ("combined", "one at a time"))
        self.assertEqual(most["choice"], "one at a time")
        self.assertLess(few["routes"]["combined"]["few"]["answers"], few["routes"]["one at a time"]["few"]["answers"])

    def test_without_knowing_how_many_help_it_says_what_the_choice_rests_on(self):
        r = self.pick(changes=[f"c{i}" for i in range(6)])
        self.assertIn("helpful", r["why"])

    def test_one_change_is_a_plain_comparison(self):
        self.assertEqual(self.pick(changes=["model"])["choice"], "package")

    def test_options_for_one_thing(self):
        two = self.pick(changes=None, options=["a", "b"])
        six = self.pick(changes=None, options=list("abcdef"))
        self.assertEqual(six["choice"], "screen, then the best")
        self.assertIn(two["choice"], ("all against today", "screen, then the best"))

    def test_no_route_within_the_limit_or_the_items_means_no_test(self):
        for kw in ({"per_answer": 5000, "limit": 100_000}, {"items_available": 20}):
            r = self.pick(**kw)
            self.assertEqual(r["choice"], "no test")
            self.assertIn("do not run", r["why"])

    def test_a_guess_is_marked(self):
        self.assertTrue(any("differ" in g for g in self.pick()["guesses"]))
        self.assertFalse(any("differ" in g for g in self.pick(differ=0.25)["guesses"]))

    def test_what_cannot_be_chosen_for_is_refused(self):
        for bad in ({"changes": ["a"] * 2}, {"changes": [f"c{i}" for i in range(9)]}, {"question": "?"}, {"smallest_useful": 15}, {"options": ["x"]},
                    {"helpful": "some"}, {"smallest_useful": 0.3, "differ": 0.2}):
            with self.assertRaises(c.Stop, msg=bad):
                self.pick(**bad)


class WhenItDoesNotFit(unittest.TestCase):
    """Found when a project tried `choose` on 204 fixed items that cost nothing."""
    FIXED = {"options": ["a", "b", "c"], "question": "which", "smallest_useful": 0.05, "differ": 0.14, "good_now": 0.5, "items_available": 204}

    def test_it_names_the_smallest_gain_the_items_can_prove(self):
        r = s.choose(self.FIXED)
        self.assertEqual(r["choice"], "no test")
        self.assertTrue(0.08 <= r["provable"] <= 0.20, r["provable"])
        self.assertIn(f"{r['provable']:.0%}", r["why"])
        self.assertNotEqual(s.choose({**self.FIXED, "smallest_useful": r["provable"], "differ": max(0.14, r["provable"] * 1.2)})["choice"], "no test")

    def test_a_free_test_is_not_called_a_waste(self):
        r = s.choose({**self.FIXED, "per_answer": 0})
        self.assertEqual(r["choice"], "too small to prove it")
        self.assertNotIn("wastes", r["why"])
        self.assertIn("simplest", r["why"])

    def test_items_that_share_a_source_need_more(self):
        one = s.choose({**self.FIXED, "items_available": 4000})
        many = s.choose({**self.FIXED, "items_available": 4000, "groups": 200})
        size = [min(x["few"]["items"] for x in r["routes"].values()) for r in (one, many)]
        self.assertGreater(size[1], 2 * size[0])

    def test_groups_without_items_or_more_than_items_are_refused(self):
        for bad in ({"items_available": None, "groups": 20}, {"groups": 300}, {"groups": 0}):
            with self.assertRaises(c.Stop, msg=bad):
                s.choose({**self.FIXED, **bad})

    def test_the_words_fit_what_was_asked(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            s.show_choice(s.choose({**self.FIXED, "items_available": 4000}), 0)
        self.assertNotIn("every change", said.getvalue())
        self.assertRegex(said.getvalue(), r"all against today: about [\d,]+ answers \(\d+ items to prove\)")


class SecondTrial(unittest.TestCase):
    """516 searches from 60 documents, scored by program, two changes to how a table is cut."""
    CUTS = {"changes": ["head line on tables", "head line on lists"], "question": "whether", "smallest_useful": 0.05, "differ": 0.12, "good_now": 0.5}

    def test_whether_names_the_next_best_with_its_cost(self):
        r = s.choose(self.CUTS)
        self.assertEqual(r["choice"], "package")
        self.assertIn(r["runner_up"], ("combined", "one at a time"))
        self.assertGreater(r["routes"][r["runner_up"]]["few"]["answers"], r["routes"]["package"]["few"]["answers"])

    def test_changes_that_clash_have_no_package(self):
        with self.assertRaises(c.Stop):
            s.choose({**self.CUTS, "clash": True})

    def test_it_says_which_bound_was_passed(self):
        both = s.choose({**self.CUTS, "question": "which", "items_available": 516, "per_answer": 5000, "limit": 4_000_000})["why"]
        self.assertIn("516 items you have", both)
        self.assertIn("limit of 4,000,000", both)
        items = s.choose({**self.CUTS, "question": "which", "items_available": 516, "per_answer": 5000, "limit": 400_000_000})["why"]
        self.assertNotIn("limit of", items)
        cost = s.choose({**self.CUTS, "question": "which", "per_answer": 5000, "limit": 4_000_000})["why"]
        self.assertNotIn("items you have", cost)

    def test_with_groups_it_agrees_with_compare_plan(self):
        """Without groups it said 451 items where plan gave 64 % at 516."""
        r = s.choose({**self.CUTS, "items_available": 4300, "groups": 500})
        n = r["routes"]["package"]["few"]["items"]
        d = {**design(2, n, groups=round(n * 500 / 4300), differ=0.12, smallest_useful=0.05), "looks": [{"items": n, "p": 0.05}],
             "comparisons": [{"name": "x", "base": "a", "new": "b", "claim": "better", "if_shown": "ship", "if_not_shown": "keep"}]}
        found = c.simulate(d, 0.05, c.ALIKE[-1], 1500, random.Random(1), 1)[0]
        self.assertTrue(0.74 <= found <= 0.92, (n, found))


class Rules(unittest.TestCase):
    """A rule for choosing, tried where nothing is better: one project's took the richer method when its lead was proven or over 3 points."""

    def test_a_small_lead_as_a_rule_often_picks_something_that_is_not_better(self):
        r = s.rule({"items": 204, "differ": 0.14, "options": 3, "lead": 0.03, "smallest_useful": 0.05})
        self.assertTrue(0.20 <= r["by_lead"] <= 0.35, r)
        self.assertLessEqual(r["by_proof"], 0.055)
        self.assertGreater(r["finds_by_lead"], r["finds_by_proof"])

    def test_one_option_agrees_with_the_normal_curve(self):
        r = s.rule({"items": 200, "differ": 0.2, "options": 1, "lead": 0.05, "smallest_useful": 0.1})
        self.assertAlmostEqual(r["by_lead"], 0.057, delta=0.012)
        self.assertAlmostEqual(r["by_proof"], 0.025, delta=0.008)

    def test_a_rule_without_its_numbers_is_refused(self):
        for bad in ({"items": 0}, {"lead": 3}, {"options": 0}, {"differ": None}):
            with self.assertRaises(c.Stop, msg=bad):
                s.rule({"items": 204, "differ": 0.14, "options": 3, "lead": 0.03, "smallest_useful": 0.05, **bad})


class CommandLine(unittest.TestCase):
    def run_it(self, *args):
        said, wrong = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(wrong):
            code = s.main([str(a) for a in args])
        return code, said.getvalue(), wrong.getvalue()

    def files(self, folder, effect=lambda on: 1.2 * on[0], **kw):
        t = Path(folder)
        (t / "design.json").write_text(json.dumps(design(3, 120, **kw)), encoding="utf-8")
        (t / "items.jsonl").write_text("".join(json.dumps(x) + "\n" for x in item_list(120)), encoding="utf-8")
        made = self.run_it("sheet", t / "design.json", t / "items.jsonl", t / "sheet.jsonl")
        if made[0] == 0:
            sheet = [json.loads(x) for x in (t / "sheet.jsonl").read_text(encoding="utf-8").splitlines()]
            (t / "grades.jsonl").write_text("".join(json.dumps(x) + "\n" for x in answers(sheet, effect, random.Random(1))), encoding="utf-8")
        return t, made

    def freeze(self, t, *names):
        for args in (["init", "-q"], ["add", *names], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=t, check=True, capture_output=True)

    def test_from_the_sheet_to_the_final_test(self):
        with tempfile.TemporaryDirectory() as d:
            t, made = self.files(d)
            self.assertEqual(made[0], 0, made)
            self.assertIn("sheet_sha256", json.loads((t / "design.json").read_text(encoding="utf-8")))
            self.freeze(t, "design.json", "sheet.jsonl")
            self.freeze(t, "grades.jsonl")
            code, said, wrong = self.run_it("read", t / "design.json", t / "sheet.jsonl", t / "grades.jsonl")
            self.assertEqual(code, 0, wrong)
            for word in ("model: HELPS", "TAKE FORWARD", '"base": "today"', "new items", "half on"):
                self.assertIn(word, said)
            self.assertNotIn("BETTER", said)

    def test_a_sheet_changed_afterwards_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            t, _ = self.files(d)
            p = t / "sheet.jsonl"
            p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            code, said, wrong = self.run_it("read", t / "design.json", p, t / "grades.jsonl", "--trial")
            self.assertEqual((code, said), (2, ""))
            self.assertIn("sheet", wrong)

    def test_a_design_that_is_not_frozen_gives_no_result(self):
        with tempfile.TemporaryDirectory() as d:
            t, _ = self.files(d)
            code, said, wrong = self.run_it("read", t / "design.json", t / "sheet.jsonl", t / "grades.jsonl")
            self.assertEqual((code, said), (2, ""))
            self.assertIn("--trial", wrong)
            self.assertIn("TRIAL ONLY", self.run_it("read", t / "design.json", t / "sheet.jsonl", t / "grades.jsonl", "--trial")[1])

    def test_grades_for_another_mix_than_the_sheet_says_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            t, _ = self.files(d)
            rows = [json.loads(x) for x in (t / "grades.jsonl").read_text(encoding="utf-8").splitlines()]
            rows[0]["version"] = "".join("10"[int(ch)] if i == 0 else ch for i, ch in enumerate(rows[0]["version"]))
            (t / "grades.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
            code, _, wrong = self.run_it("read", t / "design.json", t / "sheet.jsonl", t / "grades.jsonl", "--trial")
            self.assertEqual(code, 2)
            self.assertIn("q0", wrong)

    def test_the_gates_come_before_the_sheet(self):
        with tempfile.TemporaryDirectory() as d:
            _, made = self.files(d, goal=None)
            self.assertEqual(made[0], 1)
            self.assertIn("Clear?", made[1])

    def test_too_few_groups_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            _, made = self.files(d, groups=5)
            self.assertEqual(made[0], 2)
            self.assertIn("groups", made[2])

    def test_nothing_helps_keeps_today_and_names_what_was_not_tried(self):
        with tempfile.TemporaryDirectory() as d:
            t, _ = self.files(d, effect=lambda on: -0.8 * sum(on))
            said = self.run_it("read", t / "design.json", t / "sheet.jsonl", t / "grades.jsonl", "--trial")[1]
            self.assertIn("Keep today's version", said)
            self.assertIn("alone", said)


if __name__ == "__main__":
    unittest.main()
