#!/usr/bin/env python3
"""Decision-logic tests for the substrate adapter's pure functions (config build + output parse).
No promptfoo/network. one21tools' CLAUDE.md: no script ships without a test of its decision logic."""
import os, shutil, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(__file__))
import substrate as sub  # noqa: E402


class TestSubstrate(unittest.TestCase):
    def test_config_one_provider_per_spec(self):
        cfg = sub.build_promptfoo_config(["p0", "p1"], [{"name": "A", "exec": "bash a.sh"},
                                                        {"name": "C", "exec": "bash c.sh"}])
        self.assertEqual([p["label"] for p in cfg["providers"]], ["A", "C"])
        self.assertEqual(cfg["providers"][0]["id"], "exec: bash a.sh")
        self.assertEqual(len(cfg["tests"]), 2)
        self.assertEqual(cfg["tests"][1]["vars"]["text"], "p1")
        self.assertEqual(cfg["tests"][1]["vars"]["prompt_id"], 1)  # prompt_id rides in vars

    def test_parse_nested_results_schema(self):
        # promptfoo 0.121 shape: rows at results.results[], prompt_id echoed in vars
        obj = {"results": {"results": [
            {"provider": {"label": "C"}, "vars": {"prompt_id": 0}, "response": {"output": "hi"}},
            {"provider": {"id": "exec: x"}, "vars": {"prompt_id": 1}, "response": {"output": "yo"}},
        ]}}
        rows = sub.parse_promptfoo_output(obj)
        self.assertEqual(rows[0], {"prompt_id": 0, "arm": "C", "output": "hi"})
        self.assertEqual(rows[1]["arm"], "exec: x")
        self.assertEqual(rows[1]["prompt_id"], 1)

    def test_parse_flat_results_and_string_response(self):
        obj = {"results": [{"provider": "A", "response": "plain"}]}
        rows = sub.parse_promptfoo_output(obj)
        self.assertEqual(rows[0]["arm"], "A")
        self.assertEqual(rows[0]["output"], "plain")

    def test_unwrap_cli_output(self):
        asked = ["claude", "-p", "--output-format", "json"]
        self.assertEqual(sub.unwrap_cli_output('{"text": "hello"}', asked), "hello")  # grok envelope
        self.assertEqual(sub.unwrap_cli_output('{"result": "hi"}', asked), "hi")   # claude envelope
        self.assertEqual(sub.unwrap_cli_output("plain text"), "plain text")        # not JSON -> raw
        self.assertEqual(sub.unwrap_cli_output(""), "")                            # empty
        self.assertEqual(sub.unwrap_cli_output(None), "")                          # None -> ""
        self.assertEqual(sub.unwrap_cli_output('{"other": 1}'), '{"other": 1}')    # no text field -> raw

    def test_parse_unwraps_envelope_output(self):
        obj = {"results": {"results": [
            {"provider": {"label": "with"}, "vars": {"prompt_id": 0},
             "response": {"output": '{"text": "the answer"}'}}]}}
        self.assertEqual(sub.parse_promptfoo_output(
            obj, {"with": ["grok", "--output-format", "json"]})[0]["output"], "the answer")

    def test_a_failed_promptfoo_call_is_an_error_row_not_an_empty_output(self):
        # Round 4: each of these became {'output': ''} with no error and was graded as quality 0.
        obj = {"results": {"results": [
            {"provider": {"label": "C"}, "vars": {"prompt_id": 0},
             "response": {"error": "exec exit 1"}},
            {"provider": {"label": "C"}, "vars": {"prompt_id": 1}, "success": False,
             "error": "provider failed", "response": {"output": ""}},
            {"provider": {"label": "C"}, "vars": {"prompt_id": 2}},
            {"provider": {"label": "C"}, "vars": {"prompt_id": 3}, "success": True,
             "response": {"output": "fine"}},
        ]}}
        rows = sub.parse_promptfoo_output(obj)
        self.assertEqual([r.get("error") for r in rows],
                         ["exec exit 1", "provider failed", "no output", None])

    def test_promptfoo_runs_with_the_detached_env(self):
        # Round 5: the round-4 env fix covered native arms only; promptfoo inherited the session.
        from unittest import mock
        seen = {}

        def fake_run(cmd, **kw):
            seen.update(kw)
            raise RuntimeError("stop after capture")
        with mock.patch.object(sub.subprocess, "run", fake_run), \
                mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "p"}):
            with self.assertRaises(RuntimeError):
                sub.PromptfooSubstrate().run([{"id": "t", "prompt": "x"}],
                                             [{"name": "with", "cmd": ["true"]}])
        self.assertNotIn("CLAUDECODE", seen["env"])
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", seen["env"])

    def test_make_substrate_dispatch(self):
        self.assertEqual(sub.make_substrate("native").name, "native")
        self.assertEqual(sub.make_substrate("promptfoo").name, "promptfoo")

    def test_promptfoo_substrate_is_version_pinned(self):
        # ADR 0058: a benchmark harness must not track a moving head (@latest)
        old = os.environ.pop("SKILL_BENCH_PROMPTFOO_BIN", None)
        try:
            s = sub.PromptfooSubstrate()
            self.assertIn(sub.PromptfooSubstrate.PIN, s.argv)
            self.assertNotIn("latest", " ".join(s.argv))
        finally:
            if old is not None:
                os.environ["SKILL_BENCH_PROMPTFOO_BIN"] = old


def _stub(body):
    """A stub CLI (python script) in a fresh temp dir; returns its argv. The argv names the
    interpreter: Windows cannot launch a file by its #! line ([WinError 193])."""
    d = tempfile.mkdtemp(prefix="stubcli-")
    p = os.path.join(d, "cli")
    with open(p, "w", encoding="utf-8") as f:
        f.write("import os, sys, time\n" + body + "\n")
    return [sys.executable, p]


class TestNativeSubstrate(unittest.TestCase):
    def _run(self, body, timeout=30, prompt="p0", stdin=False):
        arm = {"name": "A", "cmd": _stub(body)}
        self.addCleanup(shutil.rmtree, os.path.dirname(arm["cmd"][1]), ignore_errors=True)
        if stdin:
            arm["stdin"] = True
        rows = sub.NativeSubstrate(workers=2, timeout=timeout).run([prompt], [arm])
        self.assertEqual(len(rows), 1)
        return rows[0]

    # The CLIs an arm drives (claude -p, grok -p) write UTF-8 whatever the platform's own
    # encoding is. Arrow, e-acute, right curly quote, emoji: the curly quote's UTF-8 bytes hold
    # 0x9D, which Windows' default cp1252 cannot decode at all.
    UTF8_TEXT = "arrow \u2192 e-acute \u00e9 quote \u201d emoji \U0001F600"

    def test_utf8_output_comes_back_intact(self):
        # On Windows (cp1252) a reply with a curly quote came back as '' with NO error (the
        # reader thread died on byte 0x9D), so a lost generation was graded as quality 0; a
        # reply without that byte came back garbled.
        r = self._run("sys.stdout.buffer.write(%a.encode('utf-8'))" % self.UTF8_TEXT)
        self.assertEqual(r["output"], self.UTF8_TEXT)
        self.assertNotIn("error", r)

    def test_utf8_envelope_output_comes_back_intact(self):
        envelope = __import__("json").dumps({"result": self.UTF8_TEXT, "is_error": False},
                                            ensure_ascii=False)
        r = self._run("sys.stdout.buffer.write(%a.encode('utf-8'))" % envelope)
        self.assertEqual(r["output"], self.UTF8_TEXT)
        self.assertNotIn("error", r)

    def test_a_stdin_prompt_reaches_the_arm_as_utf8(self):
        # On Windows the prompt was encoded as cp1252: UnicodeEncodeError escaped the pool and
        # aborted the run (arrow, emoji), or the arm got non-UTF-8 bytes (e-acute as 0xE9).
        # The prompt's bytes go through unchanged: text mode on Windows turned each "\n" into
        # "\r\n", so the arm was asked a different prompt than the one recorded.
        prompt = self.UTF8_TEXT + "\nsecond line\n"
        r = self._run("sys.stdout.write(sys.stdin.buffer.read().hex())",
                      prompt=prompt, stdin=True)
        self.assertNotIn("error", r)
        self.assertEqual(bytes.fromhex(r["output"]), prompt.encode("utf-8"))

    def test_an_argv_prompt_reaches_the_arm_intact(self):
        r = self._run("sys.stdout.write(sys.argv[-1].encode('utf-8').hex())", prompt=self.UTF8_TEXT)
        self.assertNotIn("error", r)
        self.assertEqual(bytes.fromhex(r["output"]).decode("utf-8"), self.UTF8_TEXT)

    def test_a_prompt_that_is_not_valid_unicode_is_an_error_row_not_a_crash(self):
        # A lone surrogate has no UTF-8 form. errors="replace" sent "?" in its place on stdin
        # with no error (the arm answered a different prompt); as an argv element it raised out
        # of the pool on Linux and aborted the run.
        for stdin in (True, False):
            with self.subTest(stdin=stdin):
                r = self._run("sys.stdout.write('answered')", prompt="bad \ud800 prompt",
                              stdin=stdin)
                self.assertEqual(r["output"], "")
                self.assertIn("prompt", r["error"])
                self.assertIn("UTF-8", r["error"])
                self.assertLessEqual(len(r["error"]), 200)  # bench_skill keeps the first 200

    def test_undecodable_output_bytes_are_an_error_row_not_a_crash(self):
        # On Linux UnicodeDecodeError escaped the pool and aborted the run, losing every paid
        # generation; on Windows the bytes came back as cp1252 letters; with errors="replace"
        # each bad byte became U+FFFD and the damaged reply was graded. A reply that is not
        # UTF-8 is a failed call: an error row, excluded, and the run carries on.
        r = self._run("sys.stdout.buffer.write(b'ok \\xff\\xfe end')")
        self.assertEqual(r["output"], "")
        self.assertIn("not UTF-8", r["error"])

    def test_a_cp1252_reply_is_an_error_row_that_names_the_fix(self):
        # What a Python wrapper arm's print('naïve café') writes on Windows (cp1252: 0xEF,
        # 0xE9). It came back as 'na\ufffdve caf\ufffd' with no error and was graded.
        r = self._run("sys.stdout.buffer.write(%a.encode('cp1252'))" % "na\u00efve caf\u00e9")
        self.assertEqual(r["output"], "")
        self.assertNotIn("\ufffd", r["error"])
        for part in ("not UTF-8", "must write UTF-8", "PYTHONUTF8=1"):
            self.assertIn(part, r["error"])
        # bench_skill records the first 200 characters of a generation error: the fix must
        # be inside them.
        self.assertLessEqual(len(r["error"]), 200)

    def test_non_utf8_stderr_of_a_failed_call_is_quoted_not_a_crash(self):
        # stderr is only quoted in the error message, so a bad byte there is replaced.
        r = self._run("sys.stderr.buffer.write(b'boom \\xff end'); sys.exit(1)")
        self.assertIn("exit 1", r["error"])
        self.assertIn("boom \ufffd end", r["error"])

    def test_a_failed_calls_utf8_stderr_is_in_the_error_not_a_crash(self):
        # On Windows the stderr reader died on byte 0x9D, r.stderr was None and AttributeError
        # escaped the pool and aborted the run.
        r = self._run("sys.stderr.buffer.write(%a.encode('utf-8')); sys.exit(1)" % self.UTF8_TEXT)
        self.assertIn("exit 1", r["error"])
        self.assertIn(self.UTF8_TEXT, r["error"])

    def test_success_row_carries_no_error(self):
        r = self._run('print(\'{"result": "ok", "is_error": false}\')')
        self.assertEqual(r["output"], "ok")
        self.assertNotIn("error", r)

    def test_nonzero_exit_is_an_error_row_not_an_output(self):
        # a usage-limited CLI: exit 1, empty stdout. Grading it would score a failure as quality.
        r = self._run('sys.stderr.write("usage limit reached"); sys.exit(1)')
        self.assertIn("exit 1", r["error"])
        self.assertIn("usage limit", r["error"])

    def test_envelope_is_error_is_an_error_row_even_at_exit_zero(self):
        r = self._run('print(\'{"result": "Credit balance is too low", "is_error": true}\')')
        self.assertIn("is_error", r["error"])

    def test_timeout_is_an_error_row_not_a_crash(self):
        # TimeoutExpired used to propagate and abort the run, losing every paid generation
        r = self._run("time.sleep(5)", timeout=0.5)
        self.assertIn("timeout", r["error"])

    def test_arms_run_outside_the_callers_project(self):
        # both arms must not auto-load the caller's CLAUDE.md / .claude/skills via cwd discovery
        proj = tempfile.mkdtemp(prefix="adopter-proj-")
        self.addCleanup(shutil.rmtree, proj, ignore_errors=True)
        old = os.getcwd()
        os.chdir(proj)
        try:
            r = self._run("print(os.getcwd())")
        finally:
            os.chdir(old)
        cwd = os.path.realpath(r["output"])
        self.assertFalse(cwd.startswith(os.path.realpath(proj)), cwd)
        repo = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        self.assertFalse(cwd.startswith(repo + os.sep), cwd)

    def test_an_unlaunchable_arm_is_an_error_row_not_a_crash(self):
        # Round 4: a relative argv (["./arm.sh"]) does not exist from the neutral cwd; the
        # FileNotFoundError escaped the pool and aborted the run.
        rows = sub.NativeSubstrate(workers=1).run(["p0"], [{"name": "A", "cmd": ["./arm.sh"]}])
        self.assertIn("launch failed", rows[0]["error"])

    def test_arms_do_not_inherit_the_parent_claude_session(self):
        # Round 4: inside a Claude Code session the child inherited its session id (hangs, exit
        # 1), synced skills and reminders. The filter is hermetic_driver.detached_env's.
        planted = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "parent",
                   "CLAUDE_CODE_REMOTE_SESSION_ID": "parent", "CLAUDE_CODE_SYNC_SKILLS": "1",
                   "CLAUDE_CONFIG_DIR": "/nonexistent-cfg", "CLAUDE_CODE_OAUTH_TOKEN": "tok",
                   "SKILLBENCH_PLAIN": "kept"}
        # The arm's environment holds live credentials, and a failing test's message lands in
        # CI logs: the stub prints only the names this test reads, and every assertion below
        # compares NAMES, so no failure message can carry a value. The canary is a planted
        # name the test does not read: its value must not be in the stub's output at all.
        canary = "canary-value-that-must-not-be-printed"
        planted["SKILLBENCH_UNREAD_CANARY"] = canary
        read = sorted(set(planted) - {"SKILLBENCH_UNREAD_CANARY"} | {"CLAUDE_EFFORT", "PATH"})
        old = {k: os.environ.get(k) for k in planted}
        os.environ.update(planted)
        try:
            r = self._run("import json; print(json.dumps({k: os.environ[k] for k in %r "
                          "if k in os.environ}))" % (read,))
        finally:
            for k, v in old.items():
                os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)
        self.assertFalse(canary in r["output"],
                         "the stub printed an environment value this test does not read "
                         "(output withheld: it may hold credentials)")
        self.assertFalse("error" in r, "the stub arm failed (its output is withheld)")
        env = __import__("json").loads(r["output"])
        self.assertEqual(sorted(set(env) - set(read)), [])  # nothing but the names read
        dropped = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_REMOTE_SESSION_ID",
                   "CLAUDE_CODE_SYNC_SKILLS", "CLAUDE_EFFORT")
        # no session key, and no hermetic override
        self.assertEqual([k for k in dropped if k in env], [])
        kept = {"CLAUDE_CONFIG_DIR": "/nonexistent-cfg",   # the caller's own, kept
                "CLAUDE_CODE_OAUTH_TOKEN": "tok",          # the user's own login survives
                "SKILLBENCH_PLAIN": "kept",
                "PATH": os.environ["PATH"]}
        self.assertEqual([k for k in sorted(kept) if k not in env], [])  # each is present
        self.assertEqual([k for k in sorted(kept) if env.get(k) != kept[k]], [])  # and unchanged


class TestReplyIsWhatTheArmWrote(unittest.TestCase):
    """Outside review, December 2026: a reply was altered, or a failed call read as a reply."""
    _run = TestNativeSubstrate._run

    def test_a_plain_reply_keeps_its_spaces_and_line_ends(self):
        # The indentation of a code reply's first line was stripped and "\r\n" became "\n", so a
        # check was handed other text than the arm wrote. Only the one line end that printing
        # adds is taken off.
        for wrote, want in ((b"    return x\n", "    return x"), (b" A\r\nB\rC\n", " A\r\nB\rC"),
                            (b"x\r\n", "x"), (b"x\n\n", "x\n"), (b"x", "x")):
            with self.subTest(wrote=wrote):
                r = self._run("sys.stdout.buffer.write(%r)" % wrote)
                self.assertEqual(r["output"], want)
                self.assertNotIn("error", r)

    def test_a_json_reply_is_not_mistaken_for_a_cli_envelope(self):
        # Asked for a JSON document, an arm answered one with a "result" key: only that key's
        # value was graded.
        for doc in ('{"result": "PASS", "other": "required"}', '{"text": "a", "lang": "en"}'):
            with self.subTest(doc=doc):
                self.assertEqual(self._run("sys.stdout.write(%r)" % doc)["output"], doc)

    def test_an_envelope_is_read_when_the_arm_asked_for_one_or_it_is_marked(self):
        asked = ["claude", "-p", "--output-format", "json"]
        self.assertEqual(sub.unwrap_cli_output('{"text": "hi"}', asked), "hi")
        self.assertEqual(sub.unwrap_cli_output('{"text": "hi"}', ["x", "--output-format=json"]), "hi")
        self.assertEqual(sub.unwrap_cli_output('{"type": "result", "result": "hi"}'), "hi")
        self.assertEqual(sub.unwrap_cli_output('{"modelUsage": {}, "text": "hi"}'), "hi")

    def test_an_empty_reply_in_an_envelope_is_empty_not_the_envelope(self):
        r = self._run("print('{\"type\": \"result\", \"result\": \"\", \"is_error\": false}')")
        self.assertEqual(r["output"], "")
        self.assertNotIn("error", r)

    def test_an_envelope_that_reports_a_failure_or_holds_no_reply_is_an_error_row(self):
        for env in ('{"type": "result", "subtype": "error_max_turns", "is_error": false}',
                    '{"type": "result", "subtype": "success", "is_error": false}'):
            with self.subTest(env=env):
                self.assertIn("error", self._run("print(%r)" % env))

    def test_a_promptfoo_row_holding_a_failed_envelope_is_an_error_row(self):
        rows = sub.parse_promptfoo_output({"results": [
            {"provider": {"label": "with"}, "vars": {"prompt_id": 0}, "success": True,
             "response": {"output": '{"is_error": true, "result": "PASS"}'}}]})
        self.assertIn("is_error", rows[0].get("error", ""))

    def test_no_arm_sees_a_file_another_arm_wrote(self):
        # Every arm and task shared one working directory for the whole run.
        write = _stub("open('marker', 'w').write('x'); print(sorted(os.listdir('.')))")
        look = _stub("print(sorted(os.listdir('.')))")
        for a in (write, look):
            self.addCleanup(shutil.rmtree, os.path.dirname(a[1]), ignore_errors=True)
        rows = sub.NativeSubstrate(workers=1).run(
            ["p"], [{"name": "with", "cmd": write}, {"name": "without", "cmd": look}])
        self.assertEqual({r["arm"]: r["output"] for r in rows},
                         {"with": "['marker']", "without": "[]"})

    def test_a_nul_in_an_argument_is_an_error_row_not_a_crash(self):
        self.assertIn("error", self._run("print('x')", prompt="A\0B"))


class TestPromptfooFiles(unittest.TestCase):
    """promptfoo reads and writes UTF-8; the platform encoding garbled a reply on Windows."""

    def _run(self, write_result):
        from unittest import mock
        d = tempfile.mkdtemp(prefix="pf-test-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)

        def fake(cmd, **kw):
            write_result(cmd[cmd.index("-o") + 1])
            return mock.Mock(returncode=0, stdout=b"", stderr=b"boom \xff")
        with mock.patch.object(sub.subprocess, "run", fake):
            rows = sub.PromptfooSubstrate().run(["caf\u00e9 \u201d"],
                                                [{"name": "with", "cmd": ["x", "\u201d"]}], workdir=d)
        return d, rows

    def test_a_utf8_result_file_comes_back_intact(self):
        def write(path):
            with open(path, "wb") as f:
                f.write('{"results": [{"provider": {"label": "with"}, "vars": {"prompt_id": 0}, '
                        '"response": {"output": "caf\u00e9 \u201d"}}]}'.encode("utf-8"))
        d, rows = self._run(write)
        self.assertEqual(rows[0]["output"], "caf\u00e9 \u201d")
        with open(os.path.join(d, "arm_with.sh"), "rb") as f:
            shim = f.read()
        self.assertNotIn(b"\r", shim)                         # bash reads "\r" as part of a word
        self.assertIn("\u201d".encode("utf-8"), shim)

    def test_a_result_file_that_is_missing_or_unreadable_is_error_rows_not_a_crash(self):
        # The generations are paid for by then, and so are the earlier repetitions.
        def garbage(path):
            with open(path, "wb") as f:
                f.write(b'{"results": "\xff')
        for write in (garbage, lambda path: None):
            _, rows = self._run(write)
            self.assertEqual([(r["prompt_id"], r["arm"]) for r in rows], [(0, "with")])
            self.assertIn("promptfoo", rows[0]["error"])


if __name__ == "__main__":
    unittest.main()
