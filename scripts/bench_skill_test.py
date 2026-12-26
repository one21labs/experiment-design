#!/usr/bin/env python3
"""Decision-logic tests for bench_skill.py orchestration (grade_all + aggregate), with a FAKE judge
so no CLI/network runs. Proves the with/without delta + verdict math end-to-end offline."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(__file__))
import bench_skill as bs  # noqa: E402


class FakeJudge:
    """Returns a scripted met pattern per (task, output) so grading is deterministic."""
    name = "fake"

    def __init__(self, script):
        self.script = script  # dict: output -> list[bool]

    def grade(self, prompt, schema):
        # find which output is embedded in the prompt
        for out, mets in self.script.items():
            if out in prompt:
                return {"expectations": [{"id": i + 1, "met": m, "why": ""} for i, m in enumerate(mets)]}
        return {"expectations": []}


EVALS = [{"id": "t1", "task": "task one", "expectations": ["e1", "e2"]},
         {"id": "t2", "task": "task two", "expectations": ["e1", "e2"]}]


class TestBenchSkill(unittest.TestCase):
    def test_grade_all_rep_tagged_bids_are_unique(self):
        # ADR 0058: reps are distinct cells, never collapsed — a single pass can't
        # separate reliably-good from lucky
        judge = FakeJudge({"outA": [True, True], "outB": [False, False]})
        rows = [{"prompt_id": "t1", "arm": "with", "output": "outA", "rep": 1},
                {"prompt_id": "t1", "arm": "with", "output": "outB", "rep": 2}]
        cells, _ = bs.grade_all(rows, {e["id"]: e for e in EVALS}, judge)
        self.assertEqual({c["bid"] for c in cells}, {"t1:with:r1", "t1:with:r2"})
        self.assertEqual(len({c["bid"] for c in cells}), len(cells))

    def test_grade_all_maps_outputs_to_met(self):
        gen = [{"prompt_id": "t1", "arm": "with", "output": "GOOD1"},
               {"prompt_id": "t1", "arm": "without", "output": "BAD1"}]
        judge = FakeJudge({"GOOD1": [True, True], "BAD1": [True, False]})
        cells, _ = bs.grade_all(gen, {e["id"]: e for e in EVALS}, judge)
        self.assertEqual(cells[0]["met"], {1: True, 2: True})
        self.assertEqual(cells[1]["met"], {1: True, 2: False})
        self.assertEqual(cells[0]["arm"], "with")

    def test_aggregate_delta_and_keep_verdict(self):
        # with beats without on both tasks -> positive delta, KEEP
        cells = [
            {"bid": "t1:with", "arm": "with", "scenario": "t1", "met": {1: True, 2: True}},
            {"bid": "t1:without", "arm": "without", "scenario": "t1", "met": {1: True, 2: False}},
            {"bid": "t2:with", "arm": "with", "scenario": "t2", "met": {1: True, 2: True}},
            {"bid": "t2:without", "arm": "without", "scenario": "t2", "met": {1: False, 2: False}},
        ]
        agg = bs.aggregate(cells)
        self.assertEqual(agg["arm_means"]["with"], 1.0)
        self.assertEqual(agg["arm_means"]["without"], 0.25)
        self.assertEqual(agg["per_scenario"]["t1"], 0.5)
        self.assertEqual(agg["per_scenario"]["t2"], 1.0)
        # TWO scenarios cannot support KEEP however lopsided the means look: t(df=1) is 12.706, so
        # the interval is enormous. This asserted KEEP until 2026-07-27 — a claim off two data
        # points, which is the shape a reviewer rejects first.
        self.assertEqual(agg["with_minus_without"]["verdict"], "INCONCLUSIVE")

    def test_a_real_effect_reaches_keep_once_enough_scenarios_carry_it(self):
        # Same direction as above, at six scenarios with a consistent margin: now callable.
        cells = []
        for i in range(6):
            cells += [{"bid": f"t{i}:with", "arm": "with", "scenario": f"t{i}",
                       "met": {1: True, 2: True}},
                      {"bid": f"t{i}:without", "arm": "without", "scenario": f"t{i}",
                       "met": {1: True, 2: i == 0}}]
        v = bs.aggregate(cells)["with_minus_without"]
        self.assertEqual(v["verdict"], "KEEP")
        self.assertGreater(v["win_rate"], 0.6)

    def test_no_benefit_is_inconclusive_not_a_cut(self):
        # One scenario, identical arms. The old rule called this CUT-CANDIDATE off a zero point
        # estimate; with no interval it supports nothing. CUT requires an equivalence result.
        cells = [
            {"bid": "t1:with", "arm": "with", "scenario": "t1", "met": {1: True}},
            {"bid": "t1:without", "arm": "without", "scenario": "t1", "met": {1: True}},
        ]
        self.assertEqual(bs.aggregate(cells)["with_minus_without"]["verdict"], "INCONCLUSIVE")

    def test_an_ungradable_cell_is_recorded_and_excluded_never_scored_zero(self):
        # judge.met_map raises JudgeError on a malformed reply; one bad cell must neither end the
        # run nor enter the arm as a 0 (that charges a judge failure to the skill).
        from judge import JudgeError

        class Flaky(FakeJudge):
            def grade(self, prompt, schema):
                if "BROKEN" in prompt:
                    raise JudgeError("malformed judge reply")
                return super().grade(prompt, schema)
        gen = [{"prompt_id": "t1", "arm": "with", "output": "GOOD1"},
               {"prompt_id": "t1", "arm": "without", "output": "BROKEN", "rep": 2}]
        cells, errs = bs.grade_all(gen, {e["id"]: e for e in EVALS}, Flaky({"GOOD1": [True, True]}))
        self.assertEqual([c["bid"] for c in cells], ["t1:with:r1"])
        self.assertEqual([e["bid"] for e in errs], ["t1:without:r2"])

    def test_practical_bar_is_passed_through_and_arm_means_subtract_to_the_delta(self):
        cells = []
        for i in range(6):
            cells += [{"bid": f"t{i}:with", "arm": "with", "scenario": f"t{i}",
                       "met": {1: True, 2: True}},
                      {"bid": f"t{i}:without", "arm": "without", "scenario": f"t{i}",
                       "met": {1: True, 2: i == 0}}]
        cells.append({"bid": "t9:with", "arm": "with", "scenario": "t9", "met": {1: False, 2: False}})
        agg = bs.aggregate(cells, practical=0.3)
        v = agg["with_minus_without"]
        self.assertEqual(v["practical"], 0.3)
        self.assertEqual(v["verdict"], "INCONCLUSIVE")       # KEEP at 0.0, not at a 0.3 bar
        self.assertEqual(bs.aggregate(cells)["with_minus_without"]["verdict"], "KEEP")
        self.assertEqual(v["dropped_scenarios"], ["t9"])    # one-arm scenario named, not silent
        m = agg["arm_means"]
        self.assertAlmostEqual(m["with"] - m["without"], v["mean"], places=3)

    def test_practical_flag_reaches_the_cli(self):
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "bench_skill.py"), "--help"], capture_output=True, text=True)
        self.assertIn("--practical", r.stdout)

    def test_partial_judge_reply_is_excluded_not_defaulted_false(self):
        gen = [{"prompt_id": "t1", "arm": "with", "output": "PARTIAL"}]
        judge = FakeJudge({"PARTIAL": [True]})  # only 1 of 2 expectations returned
        cells, errs = bs.grade_all(gen, {e["id"]: e for e in EVALS}, judge)
        self.assertEqual(cells, [])  # a missing grade is a judge failure, never a quality 0
        self.assertEqual(len(errs), 1)

    def test_a_failed_generation_is_excluded_and_never_graded(self):
        # a usage-limited CLI exits 1 with empty stdout: grading "" scores the failure as quality
        class Spy(FakeJudge):
            calls = 0

            def grade(self, prompt, schema):
                Spy.calls += 1
                return super().grade(prompt, schema)
        gen = [{"prompt_id": "t1", "arm": "with", "output": "GOOD1"},
               {"prompt_id": "t1", "arm": "without", "output": "", "error": "exit 1: usage limit"}]
        cells, errs = bs.grade_all(gen, {e["id"]: e for e in EVALS}, Spy({"GOOD1": [True, True]}))
        self.assertEqual([c["bid"] for c in cells], ["t1:with:r1"])
        self.assertEqual(errs[0]["bid"], "t1:without:r1")
        self.assertIn("generation", errs[0]["error"])
        self.assertEqual(Spy.calls, 1)

    def test_report_carries_the_same_family_judge_caveat(self):
        import json, tempfile
        from unittest import mock

        class Sub:
            def run(self, prompts, arms):
                return [{"prompt_id": i, "arm": a["name"], "output": "GOOD1"}
                        for i in range(len(prompts)) for a in arms]
        judge = FakeJudge({"GOOD1": [True, True]})
        judge.fallback_note = "judge fell back to the generators' family"
        with tempfile.TemporaryDirectory() as d:  # removed with everything the run wrote
            ev = os.path.join(d, "evals.json")
            with open(ev, "w", encoding="utf-8") as f:
                json.dump(EVALS, f)
            out = os.path.join(d, "report.json")
            argv = ["bench_skill.py", "--evals", ev, "--with-cmd", json.dumps([sys.executable]),
                    "--without-cmd", json.dumps([sys.executable]),
                    "--reps", "1", "--yes", "--out", out]
            with mock.patch.object(bs, "make_substrate", lambda n: Sub()), \
                    mock.patch.object(bs, "make_judge", lambda n: judge), \
                    mock.patch.object(sys, "argv", argv), mock.patch("sys.stderr"):
                bs.main()
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["judge_fallback"], judge.fallback_note)

    def test_relative_arm_paths_are_refused_before_any_spend(self):
        # Round 4: arms run from an empty temp dir, so a relative skill path silently loaded
        # nothing (with=0, 0 errors) and a relative argv[0] crashed the run.
        import json, subprocess, tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "skills", "x"))
            open(os.path.join(d, "skills", "x", "SKILL.md"), "w").close()
            ev = os.path.join(d, "evals.json")
            with open(ev, "w") as f:
                json.dump(EVALS, f)
            absolute = os.path.join(d, "skills", "x", "SKILL.md")
            self.assertEqual(bs.relative_path_args(["claude", "-p", "--file", absolute]), [])
            for cmd in (["claude", "-p", "--file", "skills/x/SKILL.md"], ["./arm.sh"]):
                r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"),
                                    "--evals", ev, "--with-cmd", json.dumps(cmd),
                                    "--without-cmd", '["claude", "-p"]'],
                                   capture_output=True, text=True, cwd=d)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("make them absolute", r.stderr, cmd)
                self.assertIn(cmd[-1], r.stderr)
                self.assertNotIn("[cost]", r.stderr)  # refused before the spend estimate
        r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"), "--help"],
                           capture_output=True, text=True)
        self.assertIn("must be absolute", r.stdout)

    def test_path_check_boundaries(self):
        # Round 5: a bare program name resolves via PATH, never the cwd; `--flag=value` and a
        # path-named flag's value are checked; a plain option value is never refused.
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            for name in ("claude", "sonnet", "myplug", "opus-4.5"):
                os.makedirs(os.path.join(d, name))
            open(os.path.join(d, "cfg.json"), "w").close()
            os.chdir(d)
            try:
                self.assertEqual(bs.relative_path_args(["claude", "-p", "--model", "sonnet"]), [])
                self.assertEqual(bs.relative_path_args(["claude", "--plugin-dir=myplug"]),
                                 ["--plugin-dir=myplug"])
                self.assertEqual(bs.relative_path_args(["claude", "--plugin-dir", "myplug"]),
                                 ["myplug"])
                self.assertEqual(bs.relative_path_args(["claude", "--plugin-dir=/abs/x"]), [])
                # a value that names a file by its extension, after a flag not named like a path
                self.assertEqual(bs.relative_path_args(["claude", "-c", "cfg.json"]), ["cfg.json"])
                self.assertEqual(bs.relative_path_args(["claude", "--model", "opus-4.5"]), [])
            finally:
                os.chdir(cwd)

    def test_backslash_relative_paths_are_refused_where_a_backslash_separates(self):
        # On Windows a backslash separates directories, so `.\arm.cmd`, `tools\arm.exe` and
        # `skills\x` resolve only from the caller's directory, like their slash forms. Unrefused,
        # a backslash argv[0] failed every generation after the spend approval (NO-DATA) and a
        # backslash skill path ran the arm without the skill (with=0, 0 errors). On Linux and
        # macOS a backslash is an ordinary filename character: `.\arm.cmd` is a bare program name
        # that resolves through PATH and `skills\x` is a plain option value, so nothing changes.
        import json, subprocess
        windows = os.sep == "\\"
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            for name in ("tools", "skills", "sonnet"):
                os.makedirs(os.path.join(d, name))
            # the same three names on every system: on Windows they are arm.cmd here and files
            # inside tools and skills; elsewhere they are files whose names hold a backslash
            for name in (".\\arm.cmd", "tools\\arm.exe", "skills\\x"):
                open(os.path.join(d, name), "w").close()
            ev = os.path.join(d, "evals.json")
            with open(ev, "w") as f:
                json.dump(EVALS, f)
            os.chdir(d)
            try:
                for argv in ([".\\arm.cmd"], ["tools\\arm.exe"],
                             ["claude", "--add", "skills\\x"], ["claude", "--add=skills\\x"]):
                    with self.subTest(argv=argv):
                        self.assertTrue(os.path.exists(argv[-1].split("=")[-1]))
                        self.assertEqual(bs.relative_path_args(argv),
                                         [argv[-1]] if windows else [])
                # absolute paths written with this system's separator, and a plain option value
                # that names something here, are never refused
                self.assertEqual(bs.relative_path_args([os.path.abspath(".\\arm.cmd")]), [])
                self.assertEqual(bs.relative_path_args(
                    ["claude", "--add", os.path.abspath("skills\\x")]), [])
                self.assertEqual(bs.relative_path_args(["C:\\tools\\arm.exe"]), [])
                self.assertEqual(bs.relative_path_args(["claude", "-p", "--model", "sonnet"]), [])
            finally:
                os.chdir(cwd)
            r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"),
                                "--evals", ev, "--with-cmd", json.dumps([".\\arm.cmd"]),
                                "--without-cmd", json.dumps([sys.executable])],
                               capture_output=True, text=True, cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("arm.cmd", r.stderr)            # names the argument
        self.assertNotIn("[cost]", r.stderr)          # refused before the spend estimate
        if windows:  # what is wrong, why, and what to do
            self.assertIn("relative paths", r.stderr)
            self.assertIn("empty temp dir", r.stderr)
            self.assertIn("make them absolute", r.stderr)
        else:        # a bare program name here: the PATH refusal, as before
            self.assertNotIn("make them absolute", r.stderr)
            self.assertIn("not installed, not executable, or not on PATH", r.stderr)

    def test_a_drive_relative_program_is_refused_where_drive_letters_exist(self):
        # On Windows `C:arm.cmd` (a drive letter and no root) has no separator, yet it resolves
        # against that drive's current directory, not through PATH: from the arm's empty temp
        # dir it is not found. On Linux and macOS it is a bare program name, as before.
        import json, subprocess
        windows = os.sep == "\\"
        for prog in ("C:arm.cmd", "D:arm.exe"):
            with self.subTest(prog=prog):
                self.assertEqual(bs.relative_path_args([prog, "-p"]), [prog] if windows else [])
        self.assertEqual(bs.relative_path_args(["C:\\tools\\arm.exe"]), [])  # rooted: absolute
        with tempfile.TemporaryDirectory() as d:
            ev = os.path.join(d, "evals.json")
            with open(ev, "w", encoding="utf-8") as f:
                json.dump(EVALS, f)
            r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"),
                                "--evals", ev, "--with-cmd", json.dumps(["C:arm.cmd"]),
                                "--without-cmd", json.dumps([sys.executable])],
                               capture_output=True, text=True, cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("C:arm.cmd", r.stderr)
        self.assertNotIn("[cost]", r.stderr)
        if windows:
            self.assertIn("make them absolute", r.stderr)
        else:
            self.assertIn("not installed, not executable, or not on PATH", r.stderr)


class TestScriptChecks(unittest.TestCase):
    """Per-expectation script checks (lib/script_check.py) mixed with judged expectations."""
    MIXED = [{"id": "t1", "task": "task one",
              "expectations": [{"text": "tests pass", "check": ["/c/tests"]}, "explains why"]}]

    @staticmethod
    def fake_check(results):
        def run(argv, output):
            r = results[output]
            if isinstance(r, Exception):
                raise r
            return r
        return run

    def test_check_grades_its_expectation_and_judge_sees_only_the_rest(self):
        prompts = []

        class Spy(FakeJudge):
            def grade(self, prompt, schema):
                prompts.append(prompt)
                return super().grade(prompt, schema)
        gen = [{"prompt_id": "t1", "arm": "with", "output": "GOOD"}]
        cells, errs = bs.grade_all(gen, {e["id"]: e for e in self.MIXED}, Spy({"GOOD": [True]}),
                                   run_check=self.fake_check({"GOOD": False}))
        self.assertEqual((cells[0]["met"], errs), ({1: False, 2: True}, []))
        self.assertIn("1. explains why", prompts[0])   # renumbered from 2, and alone
        self.assertNotIn("tests pass", prompts[0])

    def test_all_checks_never_call_the_judge(self):
        evals = [{"id": "t1", "task": "x", "expectations": [{"text": "a", "check": ["/c"]}]}]
        gen = [{"prompt_id": "t1", "arm": "with", "output": "GOOD"}]
        cells, errs = bs.grade_all(gen, {e["id"]: e for e in evals}, None,
                                   run_check=self.fake_check({"GOOD": True}))
        self.assertEqual((cells[0]["met"], errs), ({1: True}, []))

    def test_a_broken_check_excludes_the_cell_before_the_judge_is_paid(self):
        from script_check import CheckError

        class NoCall(FakeJudge):
            def grade(self, prompt, schema):
                raise AssertionError("judge called after a failed check")
        gen = [{"prompt_id": "t1", "arm": "with", "output": "BAD"}]
        cells, errs = bs.grade_all(gen, {e["id"]: e for e in self.MIXED}, NoCall({}),
                                   run_check=self.fake_check({"BAD": CheckError("exit 2")}))
        self.assertEqual(cells, [])
        self.assertEqual([e["bid"] for e in errs], ["t1:with:r1"])

    def test_cli_refuses_a_bad_check_before_any_spend(self):
        import json, subprocess
        cases = ((["./check.sh"], "relative paths"), ("check.sh", "argv list"), ([], "argv list"))
        # A harmless arm that is an absolute path on every system, so the run gets past the arm
        # path check and reaches the check validation. `/bin/true` is not absolute on Windows.
        arm = json.dumps([sys.executable])
        for check, msg in cases:
            with tempfile.TemporaryDirectory() as d:
                open(os.path.join(d, "check.sh"), "w").close()
                ev = os.path.join(d, "evals.json")
                with open(ev, "w") as f:
                    json.dump([{"id": "t1", "task": "x",
                                "expectations": [{"text": "a", "check": check}]}], f)
                r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"),
                                    "--evals", ev, "--with-cmd", arm, "--without-cmd", arm],
                                   capture_output=True, text=True, cwd=d)
            self.assertNotEqual(r.returncode, 0, check)
            self.assertIn(msg, r.stderr, check)
            self.assertIn("eval t1: ", r.stderr, check)  # refused by the check, not by the arm
            self.assertNotIn("[cost]", r.stderr, check)  # and before the spend estimate


class TestEvalFileShapes(unittest.TestCase):
    """--evals takes the runner's own list or a skill folder's evals/evals.json (skill-creator's
    schema, the file empirical-evals.md tells an author to write). Before this the second shape
    died on a TypeError."""

    def _write(self, d, data):
        import json
        path = os.path.join(d, "evals.json")
        with open(path, "w") as f:
            json.dump(data, f)
        return path

    def test_both_shapes_load_to_the_same_list(self):
        creator = {"skill_name": "x", "evals": [
            {"id": 1, "prompt": "task one", "expected_output": "o", "expectations": ["e1"]}]}
        with tempfile.TemporaryDirectory() as d:
            got = bs.load_evals(self._write(d, creator))
            self.assertEqual(got[0]["task"], "task one")
            self.assertEqual((got[0]["id"], got[0]["expectations"]), (1, ["e1"]))
            self.assertEqual(bs.load_evals(self._write(d, EVALS)), EVALS)

    def test_the_eval_file_is_read_as_utf8_on_every_system(self):
        # Read in the platform encoding, a Windows machine (cp1252) turned the arrow into
        # mojibake that the arm and the judge then received with no error, and died with
        # UnicodeDecodeError on a right curly quote. A leading byte-order mark (what Windows
        # PowerShell writes) is accepted too.
        import json
        cases = (("arrow", "Convert 5 km \u2192 miles", b""),
                 ("right curly quote", "Explain \u201cidempotent\u201d", b""),
                 ("byte-order mark", "Convert 5 km \u2192 miles", b"\xef\xbb\xbf"))
        for label, task, prefix in cases:
            data = [{"id": "u1", "task": task, "expectations": ["e1"]}]
            with self.subTest(label), tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "evals.json")
                with open(path, "wb") as f:
                    f.write(prefix + json.dumps(data, ensure_ascii=False).encode("utf-8"))
                self.assertEqual(bs.load_evals(path), data)

    def test_unmeasurable_shapes_are_refused_naming_the_eval(self):
        cases = (({"skill_name": "x"}, "non-empty list"),
                 ([], "non-empty list"),
                 ([{"id": 1, "expectations": ["e"]}], "eval #1"),
                 ([{"id": 1, "task": "t", "expectations": []}], "eval #1"),
                 ([{"id": "f1", "prompt": "t", "expectations": ["e"], "files": ["a.py"]}], "f1"))
        for data, msg in cases:
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(SystemExit) as cm:
                    bs.load_evals(self._write(d, data))
            self.assertIn(msg, str(cm.exception), data)


class TestMissingPrograms(unittest.TestCase):
    """A machine without the arm's program (the desktop app installs no `claude` on PATH) used to
    end NO-DATA with exit 0."""

    def test_program_is_argv0_or_the_word_after_an_env_prefix(self):
        self.assertEqual(bs.program_of(["claude", "-p"]), "claude")
        self.assertEqual(bs.program_of(["env", "A=1", "B=2", "/opt/claude", "-p"]), "/opt/claude")
        self.assertEqual(bs.program_of(["env", "-i", "A=1", "claude"]), "claude")
        self.assertEqual(bs.program_of(["env", "-u", "X", "--unset", "Y", "claude"]), "claude")
        self.assertIsNone(bs.program_of(["env", "A=1"]))
        self.assertIsNone(bs.program_of([]))

    def test_only_an_uninstalled_program_is_reported(self):
        arms = [{"name": "with", "cmd": ["env", "A=1", "claude", "-p"]},
                {"name": "without", "cmd": ["grok", "-p"]}]
        got = bs.missing_programs(arms, which=lambda p: "/bin/x" if p == "grok" else None,
                                  platform="linux")
        self.assertEqual(len(got), 1)
        self.assertIn("--with-cmd: claude is not installed", got[0])
        self.assertEqual(bs.missing_programs(arms, which=lambda p: "/bin/x", platform="linux"), [])

    def test_a_batch_file_program_is_refused_on_windows_only(self):
        # An npm-installed CLI is a .cmd shim on Windows. By bare name it fails to launch
        # (CreateProcess appends only .exe); by full path it runs through cmd.exe, which cuts
        # the prompt at the first newline and expands %NAME%: a truncated task, graded.
        shim = "C:\\Users\\u\\AppData\\Roaming\\npm\\claude.CMD"
        bat = "C:\\tools\\arm.bat"
        arms = [{"name": "with", "cmd": ["claude", "-p"]}, {"name": "without", "cmd": [bat]}]
        found = {"claude": shim, bat: bat}
        got = bs.missing_programs(arms, which=found.get, platform="win32")
        self.assertEqual(len(got), 2)
        for line, name, path in ((got[0], "--with-cmd", shim), (got[1], "--without-cmd", bat)):
            self.assertIn(name, line)
            self.assertIn(path, line)              # what was found
            self.assertIn("cmd.exe", line)         # why it cannot be used
            self.assertIn("program's .exe", line)  # what to give instead
            self.assertIn("node <path to its .js>", line)
            self.assertNotIn("not installed", line)
        # the same arms anywhere else, and every other program on Windows: no change
        for platform in ("linux", "darwin"):
            self.assertEqual(bs.missing_programs(arms, which=found.get, platform=platform), [])
        exe = {"claude": "C:\\bin\\claude.exe", bat: "C:\\bin\\arm.exe"}
        self.assertEqual(bs.missing_programs(arms, which=exe.get, platform="win32"), [])
        # a bare name whose shim comes first on PATH still launches when an .exe of that name
        # is also on PATH: CreateProcess appends .exe and finds it
        both = {"claude": shim, "claude.exe": "D:\\bin\\claude.exe"}
        self.assertEqual(bs.missing_programs(arms[:1], which=both.get, platform="win32"), [])
        gone = bs.missing_programs(arms[:1], which=lambda p: None, platform="win32")
        self.assertIn("--with-cmd: claude is not installed", gone[0])

    def test_cli_refuses_a_batch_file_arm_on_windows_before_any_spend(self):
        import json, subprocess
        windows = os.sep == "\\"
        with tempfile.TemporaryDirectory() as d:
            arm = os.path.join(d, "arm.cmd")
            with open(arm, "w", encoding="utf-8") as f:
                f.write("@echo off\n" if windows else "#!/bin/sh\n")
            os.chmod(arm, 0o755)
            ev = os.path.join(d, "evals.json")
            with open(ev, "w", encoding="utf-8") as f:
                json.dump(EVALS, f)
            r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"), "--evals", ev,
                                "--with-cmd", json.dumps([arm]),
                                "--without-cmd", json.dumps([sys.executable])],
                               capture_output=True, text=True, cwd=d)
        self.assertNotEqual(r.returncode, 0)
        if windows:
            self.assertIn(arm, r.stderr)
            self.assertIn("cmd.exe", r.stderr)
            self.assertNotIn("[cost]", r.stderr)   # refused before the spend estimate
        else:  # an ordinary executable here: the run reaches the spend guard, as before
            self.assertNotIn("cmd.exe", r.stderr)
            self.assertIn("[cost]", r.stderr)

    def test_cli_refuses_before_any_spend(self):
        import json, subprocess
        with tempfile.TemporaryDirectory() as d:
            ev = os.path.join(d, "evals.json")
            with open(ev, "w") as f:
                json.dump(EVALS, f)
            r = subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"), "--evals", ev,
                                "--with-cmd", '["no-such-program-xyz", "-p"]',
                                "--without-cmd", '["no-such-program-xyz", "-p"]', "--yes"],
                               capture_output=True, text=True, cwd=d)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not installed, not executable, or not on PATH", r.stderr)
        self.assertNotIn("[cost]", r.stderr)


class Consistency(unittest.TestCase):
    """Whether a skill is followed the same way each time, beside whether it helps."""

    @staticmethod
    def cells(arm, scenario, *reps):
        return [{"bid": f"{scenario}:{arm}:r{i}", "arm": arm, "scenario": scenario, "met": dict(enumerate(met, 1))}
                for i, met in enumerate(reps, 1)]

    EV = {"t1": {"id": "t1", "expectations": ["names the unit", {"text": "cites the page", "check": ["x"]}, "asks first"]}}

    def test_each_step_is_counted_as_every_time_sometimes_or_never(self):
        r = bs.consistency(self.cells("with", "t1", (True, True, False), (True, False, False), (True, True, False)), self.EV)
        self.assertEqual((r["with"]["every"], r["with"]["some"], r["with"]["none"]), (1, 1, 1))
        self.assertEqual(r["with"]["varied"], [{"task": "t1", "step": "cites the page", "met": "2 of 3"}])

    def test_the_arms_are_kept_apart(self):
        r = bs.consistency(self.cells("with", "t1", (True,) * 3, (True,) * 3) + self.cells("without", "t1", (False,) * 3, (True,) * 3), self.EV)
        self.assertEqual((r["with"]["every"], r["without"]["some"]), (3, 3))

    def test_one_graded_repeat_shows_nothing_about_consistency(self):
        r = bs.consistency(self.cells("with", "t1", (True, True, True)), self.EV)
        self.assertEqual((r["with"]["every"], r["with"]["not_repeated"]), (0, 3))

    def test_the_verdict_does_not_change(self):
        steady = self.cells("with", "t1", (True, True, False), (True, True, False)) + self.cells("without", "t1", (False,) * 3, (False,) * 3)
        varied = self.cells("with", "t1", (True, True, False), (False, True, True)) + self.cells("without", "t1", (False,) * 3, (False,) * 3)
        self.assertEqual(bs.aggregate(steady), bs.aggregate(varied))


class GatesBeforeTheSpend(unittest.TestCase):
    DESIGN = {
        "question": "Is the skill worth its context?", "if_keep": "it stays installed", "if_cut": "it is removed",
        "goal": {"decision": "keep the skill", "would_change": "no gain", "confirmed": "yes, keep or remove it"},
        "known": {"searched": ["earlier results"], "found": "nothing", "open": "whether it helps"},
        "pilot": {"items": 3, "saw": "whole replies"}, "usage": {"per_answer": 20000, "limit": 1_000_000}}

    def bench(self, *extra, tasks=4, design=None):
        import json, subprocess
        with tempfile.TemporaryDirectory() as d:
            ev = os.path.join(d, "evals.json")
            with open(ev, "w", encoding="utf-8") as f:
                json.dump([{"id": f"t{i}", "task": "say ok", "expectations": [{"text": "runs", "check": [sys.executable, "-c", "pass"]}]}
                           for i in range(tasks)], f)
            if design is not None:
                with open(os.path.join(d, "design.json"), "w", encoding="utf-8") as f:
                    f.write(design if isinstance(design, str) else json.dumps(design))
                extra += ("--design", os.path.join(d, "design.json"))
            arm = json.dumps([sys.executable, "-c", "print('ok')"])
            return subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"), "--evals", ev, "--with-cmd", arm,
                                   "--without-cmd", arm, *extra], capture_output=True, text=True, cwd=d)

    def test_the_cost_is_shown_without_a_design(self):
        r = self.bench()
        self.assertEqual(r.returncode, 2)
        self.assertIn("[cost] 4 tasks x 2 arms x 3 reps = 24 generations", r.stderr)
        self.assertIn("--design", r.stderr)

    def test_a_full_run_without_a_design_is_refused_even_with_yes(self):
        r = self.bench("--yes")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("NOT READY", r.stderr)
        self.assertIn("--design", r.stderr)

    def test_the_pilot_itself_needs_no_design(self):
        r = self.bench("--yes", "--reps", "1", tasks=3)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_complete_design_runs_and_reports_consistency(self):
        import json
        r = self.bench("--yes", "--reps", "2", design=self.DESIGN)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["consistency"]["with"]["every"], 4)

    def test_the_same_action_either_way_is_refused(self):
        r = self.bench("--yes", design={**self.DESIGN, "if_cut": "it stays installed"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("same action", r.stderr)

    def test_an_open_gate_is_named(self):
        r = self.bench("--yes", design={k: v for k, v in self.DESIGN.items() if k != "goal"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("Clear?", r.stderr)

    def test_a_design_that_cannot_be_read_says_so(self):
        for bad in ("{", "[]"):
            r = self.bench("--yes", design=bad)
            self.assertEqual(r.returncode, 2)
            self.assertIn("design.json", r.stderr)
            self.assertNotIn("Traceback", r.stderr)


HERE = os.path.dirname(os.path.abspath(__file__))



class TestLockdown(unittest.TestCase):
    def arms(self, cfg, extra=("--disable-slash-commands", "--strict-mcp-config")):
        base = ["/usr/bin/env", f"CLAUDE_CONFIG_DIR={cfg}", "/bin/claude", "-p", *extra]
        return [{"name": "with", "cmd": base + ["--append-system-prompt-file", "/s.md"]},
                {"name": "without", "cmd": list(base)}]

    def test_recipe_has_no_gaps(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(bs.lockdown_gaps(self.arms(d), environ={}), [])

    def test_missing_flags_named_per_arm(self):
        with tempfile.TemporaryDirectory() as d:
            gaps = bs.lockdown_gaps(self.arms(d, extra=("--strict-mcp-config",)), environ={})
        self.assertEqual(len(gaps), 2)
        self.assertIn("--disable-slash-commands", gaps[0])

    def test_config_dir_unset_differs_or_holds_user_context(self):
        bare = [{"name": n, "cmd": ["claude", "-p", "--disable-slash-commands",
                                    "--strict-mcp-config"]} for n in ("with", "without")]
        self.assertIn("unset", bs.lockdown_gaps(bare, environ={})[0])
        self.assertEqual(bs.lockdown_gaps(bare, environ={"CLAUDE_CONFIG_DIR": "/nonexistent"}), [])
        mixed = self.arms("/a")
        mixed[1] = self.arms("/b")[1]
        self.assertIn("different", bs.lockdown_gaps(mixed, environ={})[0])
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "CLAUDE.md"), "w").close()
            self.assertIn("CLAUDE.md", bs.lockdown_gaps(self.arms(d), environ={})[0])

    def test_env_prefix_ends_at_first_non_assignment(self):
        self.assertEqual(bs.config_dir_of(["env", "A=1", "CLAUDE_CONFIG_DIR=/c", "claude"], {}), "/c")
        self.assertIsNone(bs.config_dir_of(["env", "claude", "CLAUDE_CONFIG_DIR=/c"], {}))
        self.assertEqual(bs.config_dir_of(["claude"], {"CLAUDE_CONFIG_DIR": "/e"}), "/e")


class TestOutsideReview(unittest.TestCase):
    """Outside review, December 2026: what is knowable beforehand is refused before any spend."""

    def _cli(self, evals, arm=None, *more, **kw):
        import json, subprocess
        with tempfile.TemporaryDirectory() as d:
            ev = os.path.join(d, "evals.json")
            with open(ev, "w", encoding="utf-8") as f:
                json.dump(evals, f)
            arm = json.dumps(arm or [sys.executable])
            return subprocess.run([sys.executable, os.path.join(HERE, "bench_skill.py"), "--evals", ev,
                                   "--with-cmd", arm, "--without-cmd", arm, *more],
                                  capture_output=True, text=True, cwd=d, **kw)

    def _refused(self, r, *parts):
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("[cost]", r.stderr)
        for p in parts:
            self.assertIn(p, r.stderr)

    def test_two_evals_with_one_id_are_refused(self):
        # The second eval's expectations were used to grade the first one's replies.
        for ids in ((7, 7), (7, "7")):
            r = self._cli([{"id": i, "task": t, "expectations": ["e"]} for i, t in zip(ids, "AB")])
            self._refused(r, "id 7", "eval #2")

    def test_a_check_that_cannot_start_is_refused(self):
        gone = "C:\\no\\such\\check.exe" if os.name == "nt" else "/no/such/check"
        for prog in (gone, "no-such-check-xyz", ""):
            r = self._cli([{"id": "t1", "task": "x", "expectations": [{"text": "a", "check": [prog]}]}])
            self._refused(r, "eval t1", "check")

    def test_text_no_program_can_be_given_is_refused(self):
        for task in ("A\0B", "bad \ud800"):
            self._refused(self._cli([{"id": "t1", "task": task, "expectations": ["e"]}]), "t1")
        self._refused(self._cli(EVALS, [sys.executable, "a\0"]), "--with-cmd")
        self._refused(self._cli([{"id": "t1", "task": "x", "expectations": [
            {"text": "a", "check": [sys.executable, "a\0"]}]}]), "t1")

    def test_only_a_program_windows_can_start_passes(self):
        def got(name, path, **more):
            found = dict(more, **{name: path})
            return bs.missing_programs([{"name": "with", "cmd": [name]}],
                                       which=lambda p: found.get(p.replace(".exe", "_exe")
                                                                 if p.endswith(".exe") else p),
                                       platform="win32")
        for name, path in (("worker", "C:\\b\\worker.com"), ("C:\\b\\a.ps1", "C:\\b\\a.ps1"),
                           ("C:\\b\\a.js", "C:\\b\\a.js"), ("tool", "C:\\b\\tool.vbs")):
            with self.subTest(name):
                lines = got(name, path)
                self.assertEqual(len(lines), 1)
                self.assertIn(".exe", lines[0])
                self.assertIn(path, lines[0])
        self.assertEqual(got("worker.com", "C:\\b\\worker.com"), [])
        self.assertEqual(got("w", "C:\\b\\w.js", w_exe="C:\\c\\w.exe"), [])
        self.assertEqual(bs.missing_programs([{"name": "with", "cmd": ["a.js"]}],
                                             which=lambda p: "/b/a.js", platform="linux"), [])

    def test_a_relative_value_of_a_path_flag_is_refused_even_when_nothing_is_there(self):
        rel = bs.relative_path_args
        self.assertEqual(rel(["claude", "--append-system-prompt-file", "missing.md"]), ["missing.md"])
        self.assertEqual(rel(["claude", "--plugin-dir=missing"]), ["--plugin-dir=missing"])
        # no path: inline JSON, the next flag, a file the program writes in its own directory
        self.assertEqual(rel(["claude", "--settings", '{"a": 1}', "--add-dir", "-p"]), [])
        self.assertEqual(rel(["claude", "--strict-mcp-config", "x", "--output-file", "o.txt"]), [])

    def test_windows_paths_without_a_drive_or_a_root_are_refused_under_every_python(self):
        # os.path.isabs(r"\cfg.json") is True up to Python 3.12 and False from 3.13.
        if os.sep != "\\":
            self.assertEqual(bs.relative_path_args(["claude", "--add", "C:skills"]), [])
            return
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "skills"))
            os.chdir(d)
            try:
                drive, rest = os.path.splitdrive(os.path.join(os.getcwd(), "skills"))
                for v in (drive + "skills", rest):
                    self.assertTrue(os.path.exists(v), v)
                    self.assertEqual(bs.relative_path_args(["claude", "--add", v]), [v])
                    self.assertEqual(bs.relative_path_args(["claude", "--add=" + v]), ["--add=" + v])
                self.assertEqual(bs.relative_path_args(["claude", "--add", drive + rest]), [])
                self.assertEqual(bs.relative_path_args([rest]), [rest])
            finally:
                os.chdir(cwd)

    def test_the_config_dir_is_read_past_envs_own_flags(self):
        cfg = bs.config_dir_of
        self.assertEqual(cfg(["/usr/bin/env", "-i", "CLAUDE_CONFIG_DIR=/o", "claude"],
                             {"CLAUDE_CONFIG_DIR": "/clean"}), "/o")
        for flags in (["-i"], ["-u", "CLAUDE_CONFIG_DIR"], ["--unset=CLAUDE_CONFIG_DIR"]):
            self.assertIsNone(cfg(["env", *flags, "claude"], {"CLAUDE_CONFIG_DIR": "/clean"}), flags)
        self.assertEqual(cfg(["env", "-u", "X", "claude"], {"CLAUDE_CONFIG_DIR": "/c"}), "/c")

    def test_promptfoo_is_refused_on_native_windows(self):
        r = self._cli(EVALS, None, "--substrate", "promptfoo")
        if os.name == "nt":
            self._refused(r, "promptfoo", "WSL")
        else:
            self.assertIn("[cost]", r.stderr)

    def test_a_temp_dir_below_a_claude_md_is_refused(self):
        with tempfile.TemporaryDirectory() as proj:
            open(os.path.join(proj, "CLAUDE.md"), "w").close()
            tmp = os.path.join(proj, "tmp")
            os.makedirs(tmp)
            r = self._cli(EVALS, env=dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp))
            self._refused(r, "CLAUDE.md")

    def test_a_check_that_died_with_exit_1_is_named_in_the_report(self):
        import json
        check = {"text": "a", "check": [sys.executable, "-c", "raise RuntimeError('broken')"]}
        r = self._cli([{"id": "t1", "task": "x", "expectations": [check]}],
                      [sys.executable, "-c", "print('hi')"], "--reps", "1", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("RuntimeError: broken", str(json.loads(r.stdout).get("checks_that_crashed")))


if __name__ == "__main__":
    unittest.main()
