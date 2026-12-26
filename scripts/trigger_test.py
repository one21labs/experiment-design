#!/usr/bin/env python3
"""The loading test, against a stand-in for `claude` that replays a stream. No paid call."""
import contextlib
import io
import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trigger as t

# Reads its script from the folder it lies in: lines to print ({NAME} is the planted skill), then exit code or a wait.
STUB = '''
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
plan = json.load(open(os.path.join(here, "plan.json"), encoding="utf-8"))
query = sys.stdin.read()
planted = os.listdir(".claude/skills") if os.path.isdir(".claude/skills") else []
name = planted[0] if planted else plan.get("name", "")
text = open(".claude/skills/%s/SKILL.md" % name, encoding="utf-8").read() if planted else ""
with open(os.path.join(here, "calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"query": query, "argv": sys.argv[1:], "skill": text, "files": sorted(os.listdir("."))}) + "\\n")
for line in plan["lines"]:
    print((line if isinstance(line, str) else json.dumps(line)).replace("{NAME}", name), flush=True)
time.sleep(plan.get("wait", 0))
sys.exit(plan.get("exit", 0))
'''
INIT = {"type": "system", "subtype": "init", "model": "m", "skills": ["{NAME}", "other"], "cwd": "private"}
END = {"type": "result", "subtype": "success", "is_error": False, "result": "done"}
TURNS = {"type": "result", "subtype": "error_max_turns", "is_error": True}


def calls(*uses):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": n, "input": i} for n, i in uses]}}


LOAD, OTHER = calls(("Skill", {"skill": "{NAME}"})), calls(("Glob", {"pattern": "*"}))


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.skill = self.dir / "depot"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("---\nname: depot\ndescription: >-\n  Use for\n  depot codes.\nlicense: MIT\n---\n# Depot\n", encoding="utf-8")
        (self.dir / "stub.py").write_text(STUB, encoding="utf-8")
        self.out = 0

    def go(self, lines, *extra, queries=(("what is the depot code", True),), mode=None, **plan):
        """(exit code, printed text, summary, calls made)"""
        (self.dir / "plan.json").write_text(json.dumps({"lines": lines, **plan}), encoding="utf-8")
        (self.dir / "calls.jsonl").write_text("", encoding="utf-8")
        (self.dir / "set.json").write_text(json.dumps([{"query": q, "should_trigger": s} for q, s in queries]), encoding="utf-8")
        self.out += 1
        out = self.dir / f"out{self.out}"
        argv = ["--eval-set", str(self.dir / "set.json"), "--model", "m", "--out", str(out), "--yes",
                *(mode or ["--skill-path", str(self.skill)]), *extra]
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = t.main(argv, claude=[sys.executable, str(self.dir / "stub.py")])
        made = [json.loads(x) for x in (self.dir / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        summary = json.loads((out / "summary.json").read_text(encoding="utf-8")) if (out / "summary.json").exists() else None
        return code, said.getvalue(), summary, made

    def loaded(self, lines, *extra, **plan):
        return self.go(lines, *extra, **plan)[2]["runs"][0]["loaded"]


class WhatCountsAsLoaded(Base):
    def test_a_skill_call_with_the_exact_name(self):
        self.assertIs(self.loaded([INIT, LOAD, END]), True)
        self.assertIs(self.loaded([INIT, calls(("Skill", {"skill": "other"})), END]), False)

    def test_it_runs_where_write_text_takes_no_newline(self):
        """Python 3.9, which a Mac ships, has Path.write_text(data, encoding, errors) and no `newline`."""
        def as_in_39(self, data, encoding=None, errors=None):
            with self.open("w", encoding=encoding, errors=errors) as f:
                return f.write(data)
        with mock.patch.object(Path, "write_text", as_in_39):
            self.assertIs(self.loaded([INIT, LOAD, END]), True)

    def test_reading_its_file(self):
        self.assertIs(self.loaded([INIT, calls(("Read", {"file_path": "C:\\\\x\\\\.claude\\\\skills\\\\{NAME}\\\\SKILL.md"})), END]), True)
        self.assertIs(self.loaded([INIT, calls(("Read", {"file_path": "/x/other/SKILL.md"})), END]), False)

    def test_other_calls_before_it_do_not_end_the_watch(self):
        self.assertIs(self.loaded([INIT, OTHER, LOAD, END]), True)
        self.assertIs(self.loaded([INIT, calls(("Glob", {"pattern": "*"}), ("Skill", {"skill": "{NAME}"})), END]), True)
        self.assertIs(self.loaded([INIT, OTHER, END]), False)

    def test_lines_that_are_no_records_are_passed_over(self):
        self.assertIs(self.loaded(["", "not json", "3", INIT, LOAD, END]), True)


class RunsThatSayNothing(Base):
    def null(self, lines, why, *extra, **plan):
        code, said, summary, _ = self.go(lines, *extra, **plan)
        self.assertIsNone(summary["runs"][0]["loaded"], said)
        self.assertIn(why, summary["runs"][0]["why"])
        self.assertEqual(code, 2)

    def test_a_run_without_a_clean_end(self):
        self.null([INIT, OTHER], "no result")
        self.null([INIT, OTHER, END], "exit code 1", exit=1)
        self.null([INIT, {**END, "is_error": True, "result": "usage limit"}], "usage limit")
        self.null([INIT, OTHER], "1 s", "--timeout", "1", wait=30)

    def test_a_skill_that_is_not_listed_or_has_a_twin(self):
        self.null([{**INIT, "skills": ["other"]}, LOAD, END], "not listed")
        self.null([{**INIT, "skills": ["{NAME}", "tools:depot"]}, LOAD, END], "tools:depot")

    def test_a_load_counts_whatever_follows_and_ends_the_run_at_once(self):
        start = time.time()
        self.assertIs(self.loaded([INIT, LOAD], wait=30), True)
        self.assertLess(time.time() - start, 15)
        self.assertIs(self.loaded([INIT, LOAD], exit=1), True)

    def test_out_of_turns_without_a_load_is_a_clean_no(self):
        self.assertIs(self.loaded([INIT, OTHER, TURNS], exit=1), False)

    def test_a_null_run_is_left_out_of_the_rate(self):
        rows = [{"query": "q", "should_trigger": True, "description": 0, "loaded": x} for x in (True, None, None)]
        got = t.per_query(rows)[0]
        self.assertEqual((got["rate"], got["null"], got["passed"]), (1.0, 2, True))
        got = t.per_query([{**rows[0], "loaded": None}])[0]
        self.assertEqual((got["rate"], got["passed"]), (None, None))


class TheRun(Base):
    def test_the_copy_has_its_own_name_and_the_rest_unchanged(self):
        made = self.go([INIT, LOAD, END])[3][0]
        self.assertRegex(made["skill"], r"\A---\nname: depot-[0-9a-f]{8}\ndescription: >-\n  Use for\n  depot codes\.\nlicense: MIT\n---\n# Depot\n\Z")
        self.assertIn("--strict-mcp-config", made["argv"])
        self.assertEqual(made["argv"][made["argv"].index("--setting-sources") + 1], "project")

    def test_two_descriptions_take_turns_in_going_first(self):
        _, said, summary, made = self.go([INIT, LOAD, END], "--description", "as-written", "--description", 'Say: "x"\u2014now',
                                         queries=(("a", True), ("b", True)))
        new = [json.dumps('Say: "x"\u2014now', ensure_ascii=False) in m["skill"] for m in made]
        self.assertEqual([(m["query"], n) for m, n in zip(made, new)], [("a", False), ("a", True), ("b", True), ("b", False)])
        self.assertNotIn("depot codes", made[1]["skill"])
        self.assertIn("license: MIT", made[1]["skill"])
        self.assertIn("description 2", said)

    def test_as_installed_uses_the_users_own_settings(self):
        lines = [{**INIT, "skills": ["tools:depot", "other"]}, calls(("Skill", {"skill": "tools:depot"})), END]
        code, _, summary, made = self.go(lines, mode=["--installed", "tools:depot"])
        self.assertEqual((code, summary["runs"][0]["loaded"]), (0, True))
        self.assertNotIn("--setting-sources", made[0]["argv"])
        self.assertNotIn("--strict-mcp-config", made[0]["argv"])

    def test_files_are_put_before_the_session(self):
        (self.dir / "work").mkdir()
        (self.dir / "work" / "a.txt").write_text("x", encoding="utf-8")
        self.assertIn("a.txt", self.go([INIT, LOAD, END], "--files", str(self.dir / "work"))[3][0]["files"])

    def test_the_saved_stream_holds_no_private_opening(self):
        self.go([INIT, LOAD, END])
        saved = "".join(p.read_text(encoding="utf-8") for p in (self.dir / "out1").glob("*.jsonl"))
        self.assertIn("Skill", saved)
        self.assertNotIn("private", saved)

    def test_misses_are_named_with_what_was_loaded_instead(self):
        code, said, _, _ = self.go([INIT, calls(("Skill", {"skill": "other"})), END])
        self.assertEqual(code, 1)
        self.assertRegex(said, r"MISS.*should load.*what is the depot code")
        self.assertIn("other", said)

    def test_a_skill_that_should_stay_out(self):
        self.assertEqual(self.go([INIT, OTHER, END], queries=(("a", False),))[0], 0)
        self.assertEqual(self.go([INIT, LOAD, END], queries=(("a", False),))[0], 1)


class Refusals(Base):
    def refused(self, word, argv, claude=("x",)):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said), self.assertRaises(SystemExit) as e:
            t.main(argv, claude=list(claude) if claude else None)
        self.assertNotEqual(e.exception.code, 0)
        self.assertRegex(said.getvalue() + str(e.exception.code), word)
        return said.getvalue()

    def args(self, data='[{"query": "q", "should_trigger": true}]', out="new"):
        (self.dir / "set.json").write_text(data, encoding="utf-8")
        return ["--eval-set", str(self.dir / "set.json"), "--model", "m", "--out", str(self.dir / out), "--skill-path", str(self.skill)]

    def test_nothing_is_spent_without_yes(self):
        said = self.refused("--yes", self.args() + ["--runs", "3"])
        self.assertIn("1 queries x 3 runs = 3 sessions", said)

    def test_eval_sets_that_cannot_be_used(self):
        for data in ("{", "[]", '[{"query": "q"}]', '[{"query": "", "should_trigger": true}]', '[{"query": "q", "should_trigger": "yes"}]'):
            self.refused("should_trigger", self.args(data) + ["--yes"])

    def test_a_folder_with_earlier_results(self):
        (self.dir / "old").mkdir()
        (self.dir / "old" / "summary.json").write_text("{}", encoding="utf-8")
        self.refused("not empty", self.args(out="old") + ["--yes"])

    def test_a_description_for_an_installed_skill(self):
        a = self.args()
        self.refused("--skill-path", a[:-2] + ["--installed", "depot", "--description", "x", "--yes"])

    def test_no_claude_program(self):
        found, t.shutil.which = t.shutil.which, lambda name: None
        try:
            self.refused("PATH", self.args() + ["--yes"], claude=None)
        finally:
            t.shutil.which = found


if __name__ == "__main__":
    unittest.main()
