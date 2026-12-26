#!/usr/bin/env python3
"""The gates a test passes before it spends anything. Pure functions, no network."""
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates as g

FULL = {
    "goal": {"decision": "which search ships", "would_change": "a gain of 15 points", "confirmed": "yes, it is about what ships"},
    "known": {"searched": ["our results", "published tests"], "found": "nothing on scans", "open": "does it hold on scans"},
    "pilot": {"items": 3, "saw": "all three replies were complete"},
    "usage": {"per_answer": 5000, "per_grade": 1000, "limit": 2_000_000},
}


def design(**kw):
    d = json.loads(json.dumps(FULL))
    d.update(kw)
    return {k: v for k, v in d.items() if v is not None}


def names(r):
    return [line.split(":")[0] for line in r["refused"]]


class Gates(unittest.TestCase):
    def test_a_complete_design_passes(self):
        r = g.check(design(), 200, 100)
        self.assertEqual((r["refused"], r["tier"], r["tokens"]), ([], "medium", 1_100_000))

    def test_an_empty_design_names_every_gate_in_order(self):
        self.assertEqual(names(g.check({}, 200, 100)), ["Clear?", "Known?", "Works?", "Worth it?"])

    def test_an_unclear_goal_is_refused_and_says_to_ask_the_user(self):
        for goal in (None, {}, "", {**FULL["goal"], "confirmed": " "}, {**FULL["goal"], "decision": 3}):
            r = g.check(design(goal=goal), 200, 100)
            self.assertEqual(names(r), ["Clear?"], goal)
            self.assertIn("Ask the user", r["refused"][0])

    def test_an_assumed_goal_stops_a_paid_test(self):
        """A first trial wrote "ASSUMPTION, nobody asked" as the user's words, and the plan said: freeze this, then run."""
        for goal in ({**FULL["goal"], "assumed": True}, {**FULL["goal"], "confirmed": "ASSUMPTION, nobody asked: ship if better"},
                     {**FULL["goal"], "confirmed": "nobody asked"}, {**FULL["goal"], "confirmed": "TODO"}):
            r = g.check(design(goal=goal), 200, 100)
            self.assertEqual(names(r), ["Clear?"], goal)
            self.assertIn("before the paid run", r["refused"][0])

    def test_an_assumed_goal_in_one_sentence_stops_a_light_paid_test_too(self):
        r = g.check(design(goal="Assumed: pick the default.", known="Nothing found."), 20, 0)
        self.assertEqual((r["tier"], names(r)), ("light", ["Clear?"]))

    def test_an_assumed_goal_may_go_on_when_the_test_is_free_and_is_named(self):
        r = g.check(design(goal={**FULL["goal"], "assumed": True}, usage={"per_answer": 0, "free_because": "no model"}), 500, 0)
        self.assertEqual(r["refused"], [])
        self.assertTrue(any("assumption" in n for n in r["notes"]))

    def test_the_users_own_words_are_not_taken_for_a_placeholder(self):
        for words in ("Not unless it is clearly better", "No, only the scans matter", "I assume cost matters less than quality", "Nobody should see a wrong number"):
            self.assertEqual(g.check(design(goal={**FULL["goal"], "confirmed": words}), 200, 100)["refused"], [], words)

    def test_a_placeholder_is_no_pilot(self):
        for saw in ("PLACEHOLDER, not run", "not run", "tbd"):
            self.assertEqual(names(g.check(design(pilot={"items": 3, "saw": saw}), 200, 100)), ["Works?"], saw)

    def test_a_free_test_needs_a_reason_and_no_limit(self):
        self.assertEqual(g.check(design(usage={"per_answer": 0, "free_because": "scored by program, no model"}), 1032, 0)["refused"], [])

    def test_nothing_open_means_do_not_test(self):
        r = g.check(design(known={**FULL["known"], "open": ""}), 200, 100)
        self.assertEqual(names(r), ["Known?"])
        self.assertIn("do not run the test", r["refused"][0])

    def test_a_search_of_nowhere_is_no_search(self):
        for searched in ([], [""], None):
            self.assertEqual(names(g.check(design(known={**FULL["known"], "searched": searched}), 200, 100)), ["Known?"])

    def test_a_pilot_needs_two_items_and_what_was_seen(self):
        for pilot in (None, {"items": 1, "saw": "fine"}, {"items": 3, "saw": ""}, {"items": True, "saw": "fine"}):
            self.assertEqual(names(g.check(design(pilot=pilot), 200, 100)), ["Works?"], pilot)

    def test_a_light_test_takes_sentences_and_only_a_reminder_for_the_pilot(self):
        d = design(goal="Pick the default; the user said so.", known="Nothing found in our results.", pilot=None)
        r = g.check(d, 20, 0)
        self.assertEqual((r["tier"], r["refused"]), ("light", []))
        self.assertTrue(any("2 or 3 items" in n for n in r["notes"]))
        self.assertEqual(names(g.check(d, 200, 0)), ["Clear?", "Known?", "Works?"])  # the same words are too thin for a larger one

    def test_a_light_test_still_needs_a_clear_goal(self):
        self.assertEqual(names(g.check(design(goal=None), 20, 0)), ["Clear?"])

    def test_over_the_limit_never_advises_a_smaller_test(self):
        r = g.check(design(usage={**FULL["usage"], "limit": 1_000_000}), 200, 100)
        self.assertEqual(names(r), ["Worth it?"])
        self.assertIn("1,100,000", r["refused"][0])
        self.assertIn("1,000,000", r["refused"][0])
        self.assertIn("do not run it", r["refused"][0])
        self.assertNotRegex(r["refused"][0], r"fewer|smaller|cut the items")

    def test_exactly_the_limit_passes(self):
        self.assertEqual(g.check(design(usage={**FULL["usage"], "limit": 1_100_000}), 200, 100)["refused"], [])

    def test_a_zero_needs_its_reason(self):
        usage = {"per_answer": 0, "per_grade": 1000, "limit": 200_000}
        self.assertEqual(names(g.check(design(usage=usage), 200, 100)), ["Worth it?"])
        self.assertEqual(g.check(design(usage={**usage, "free_because": "a local model"}), 200, 100)["refused"], [])

    def test_no_grades_need_no_price_for_a_grade(self):
        self.assertEqual(g.check(design(usage={"per_answer": 5000, "limit": 2_000_000}), 200, 0)["refused"], [])

    def test_a_wholly_free_test_needs_no_limit(self):
        self.assertEqual(g.check(design(usage={"per_answer": 0, "free_because": "a local program"}), 200, 0)["refused"], [])

    def test_numbers_that_are_no_numbers_are_refused(self):
        for bad in (-1, "5000", True, float("nan"), float("inf"), None):
            for field in ("per_answer", "per_grade", "limit"):
                self.assertEqual(names(g.check(design(usage={**FULL["usage"], field: bad}), 200, 100)), ["Worth it?"], (field, bad))

    def test_a_large_test_needs_a_separate_reviewer(self):
        big = design(usage={"per_answer": 5000, "per_grade": 1000, "limit": 9_000_000})
        r = g.check(big, 700, 100)
        self.assertEqual((r["tier"], names(r)), ("large", ["Sound?"]))
        self.assertIn("not your view", r["refused"][0])
        big["review"] = {"by": "another model", "found": "groups too few", "changed": "added 20 groups"}
        self.assertEqual(g.check(big, 700, 100)["refused"], [])

    def test_more_than_an_hour_is_large_although_free(self):
        free = design(usage={"per_answer": 0, "free_because": "a local model"})
        self.assertEqual(g.check(free, 200, 0, minutes=61)["tier"], "large")
        self.assertEqual(g.check(free, 200, 0, minutes=60)["tier"], "medium")
        self.assertEqual(g.check(free, 200, 0, minutes=10)["tier"], "light")

    def test_the_tier_borders(self):
        usage = {"per_answer": 1, "limit": 9_000_000}
        for answers, tier in ((300_000, "light"), (300_001, "medium"), (3_000_000, "medium"), (3_000_001, "large")):
            self.assertEqual(g.check(design(usage=usage), answers, 0)["tier"], tier)

    def test_unknown_usage_is_never_light(self):
        self.assertEqual(g.check(design(usage=None), 4, 0)["tier"], "medium")

    def test_the_sum_is_shown_beside_the_limit(self):
        line = g.sum_line(g.check(design(), 200, 100))
        for part in ("200 answers x 5,000", "100 grades x 1,000", "1,100,000", "limit 2,000,000"):
            self.assertIn(part, line)

    def test_fields_of_the_wrong_form_are_refused_and_do_not_crash(self):
        for bad in ([], 3, "words", [1]):
            r = g.check({k: bad for k in ("goal", "known", "pilot", "usage", "review")}, 200, 100)
            self.assertEqual(names(r), ["Clear?", "Known?", "Works?", "Worth it?"], bad)


ROOT = Path(__file__).resolve().parents[2]


class TheTextsAgree(unittest.TestCase):
    def test_the_example_to_copy_passes_every_gate(self):
        text = (ROOT / "skills/compare/references/files.md").read_text(encoding="utf-8")
        example = json.loads(re.search(r"```json\n(.*?)```", text, re.S)[1])
        r = g.check(example, 480, 1056, minutes=168)  # its 160 items, 3 versions, 2 judges and 63 seconds an item
        self.assertEqual((r["refused"], r["tier"]), ([], "large"))

    def test_nothing_points_to_the_old_name(self):
        old = "skills/" + "bench"
        wrong = [str(f.relative_to(ROOT)) for f in ROOT.rglob("*") if f.suffix in (".md", ".py", ".json", ".mjs", ".yml") and f.is_file()
                 and not {".git", "evidence"} & set(f.relative_to(ROOT).parts)
                 and re.search(old + r"\b|run_eval\.py", f.read_text(encoding="utf-8")) and f.name != "gates_test.py"]
        self.assertEqual(wrong, [])

    def test_every_script_and_file_the_skills_name_is_there(self):
        for skill in (ROOT / "skills").glob("*/SKILL.md"):
            text = skill.read_text(encoding="utf-8")
            for name in re.findall(r"CLAUDE_PLUGIN_ROOT\}/(scripts/[\w.]+)", text):
                self.assertTrue((ROOT / name).is_file(), name)
            for link in re.findall(r"\]\(([^)#]+)", text):
                self.assertTrue((skill.parent / link).is_file(), link)


if __name__ == "__main__":
    unittest.main()
