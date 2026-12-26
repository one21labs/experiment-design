#!/usr/bin/env python3
"""Decision-logic tests for hermetic_driver.py (repo rule: no gating plumbing without a test)."""
import json
import math
import os
import subprocess
import unittest
import unittest.mock
from types import SimpleNamespace

from hermetic_driver import (CAP_HIT_FRACTION, CLAUDE_DENY_TOOLS, build_env, capture_artifacts,
                             do_call, fresh_copy, neutral_cwd, summarize_call)

ENVELOPE = {"result": "the answer", "total_cost_usd": 0.01, "duration_ms": 900,
            "duration_api_ms": 800, "usage": {"input_tokens": 5, "output_tokens": 7},
            "stop_reason": "end_turn"}


def fake_run(returncode=0, stdout=json.dumps(ENVELOPE), stderr=""):
    def run(cmd, **kwargs):
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
    return run


class BuildEnv(unittest.TestCase):
    def test_hermetic_env(self):
        with unittest.mock.patch.dict(os.environ, {"CLAUDECODE": "1", "PATH": "/usr/bin"}, clear=False):
            env = build_env()
        self.assertNotIn("CLAUDECODE", env)
        self.assertTrue(env["CLAUDE_CONFIG_DIR"].endswith(os.path.join("issue30", "claude-config")))
        self.assertEqual(env["CLAUDE_EFFORT"], "medium")
        self.assertTrue(env["PATH"].startswith(os.path.join(os.path.expanduser("~"), ".local", "bin")))

    def test_detaches_from_parent_session_keeps_auth(self):
        parent = {"PATH": "/usr/bin", "HOME": "/root", "CLAUDECODE": "1",
                  "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_SYNC_SKILLS": "1",
                  "CLAUDE_SESSION_INGRESS_TOKEN_FILE": "/t", "CCR_SESSION_PROFILE": "p",
                  "SESSION_INGRESS_URL": "u", "CLAUDE_CODE_OAUTH_TOKEN": "tok",
                  "ANTHROPIC_API_KEY": "k", "HTTPS_PROXY": "http://proxy",
                  "CLAUDE_ENABLE_STREAM_WATCHDOG": "1"}
        with unittest.mock.patch.dict(os.environ, parent, clear=True):
            env = build_env()
        for gone in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_SYNC_SKILLS",
                     "CLAUDE_SESSION_INGRESS_TOKEN_FILE", "CCR_SESSION_PROFILE", "SESSION_INGRESS_URL"):
            self.assertNotIn(gone, env)
        for kept in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "HTTPS_PROXY",
                     "CLAUDE_ENABLE_STREAM_WATCHDOG"):
            self.assertIn(kept, env)

    def test_effort_override(self):
        self.assertEqual(build_env(effort="high")["CLAUDE_EFFORT"], "high")


class DoCall(unittest.TestCase):
    def test_limit_rejection_waits_and_reissues_without_spending_the_retry(self):
        import usage_guard
        clock = {"t": 1_000_000}
        gate = usage_guard.UsageGate(threshold=0.8, now=lambda: clock["t"], log=lambda m: None,
                                     sleep=lambda s: clock.__setitem__("t", clock["t"] + s))
        rejected = json.dumps({"type": "rate_limit_event", "rate_limit_info": {
            "status": "rejected", "resetsAt": clock["t"] + 600, "rateLimitType": "five_hour",
            "unifiedWindows": {"five_hour": {"utilization": 1.0, "resetsAt": clock["t"] + 600}}}})
        outs = iter([SimpleNamespace(returncode=1, stdout=rejected, stderr=""),
                     SimpleNamespace(returncode=0, stdout=json.dumps(ENVELOPE), stderr="")])
        call = do_call("p", "sonnet", {}, ".", run=lambda cmd, **kw: next(outs), gate=gate)
        self.assertIsNone(call["error"])
        self.assertFalse(call["retried"])
        self.assertGreaterEqual(clock["t"], 1_000_600)

    def test_success_no_retry(self):
        call = do_call("p", "sonnet", {}, ".", run=fake_run())
        self.assertIsNone(call["error"])
        self.assertFalse(call["retried"])
        self.assertEqual(call["response"], "the answer")
        self.assertEqual(call["envelope"]["total_cost_usd"], 0.01)

    def test_timestamps_always_present(self):
        for run in (fake_run(), fake_run(returncode=1)):
            call = do_call("p", "sonnet", {}, ".", run=run)
            self.assertIn("start", call["timestamps"])
            self.assertIn("end", call["timestamps"])
            self.assertLessEqual(call["timestamps"]["start"], call["timestamps"]["end"])

    def test_retry_once_then_success(self):
        calls = []

        def flaky(cmd, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return SimpleNamespace(returncode=1, stdout="", stderr="boom")
            return SimpleNamespace(returncode=0, stdout=json.dumps(ENVELOPE), stderr="")

        call = do_call("p", "sonnet", {}, ".", run=flaky)
        self.assertIsNone(call["error"])
        self.assertTrue(call["retried"])
        self.assertEqual(len(calls), 2)
        self.assertIsNone(call["first_attempt_cost_usd"])  # no envelope: charged an estimate
        self.assertIn("first_attempt_cost_usd", summarize_call(call))

    def test_gives_up_after_one_retry(self):
        calls = []

        def broken(cmd, **kwargs):
            calls.append(1)
            return SimpleNamespace(returncode=2, stdout="", stderr="dead")

        call = do_call("p", "sonnet", {}, ".", run=broken)
        self.assertIn("nonzero exit 2", call["error"])
        self.assertTrue(call["retried"])
        self.assertEqual(len(calls), 2)

    def test_timeout_is_an_error(self):
        def timeout(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 5)

        call = do_call("p", "sonnet", {}, ".", timeout=5, run=timeout)
        self.assertIn("timeout after 5s", call["error"])

    def test_bad_envelope_json_is_an_error(self):
        call = do_call("p", "sonnet", {}, ".", run=fake_run(stdout="not json"))
        self.assertIn("json parse failure", call["error"])
        self.assertEqual(call["response"], "")

    def test_deny_list_and_stdin_prompt_reach_the_command(self):
        seen = {}

        def spy(cmd, **kwargs):
            seen["cmd"], seen["input"] = cmd, kwargs.get("input")
            return SimpleNamespace(returncode=0, stdout=json.dumps(ENVELOPE), stderr="")

        do_call("the prompt", "haiku", {}, ".", run=spy)
        for tool in CLAUDE_DENY_TOOLS:
            self.assertIn(tool, seen["cmd"])
        self.assertEqual(seen["input"], b"the prompt")
        self.assertIn("haiku", seen["cmd"])

    def test_deny_list_loads_from_the_single_txt_home(self):
        # ADR 0041: deny_tools.txt is the one language-neutral home (bash reads it via mapfile).
        from pathlib import Path
        txt = Path(__file__).with_name("deny_tools.txt").read_text().split()
        self.assertEqual(CLAUDE_DENY_TOOLS, txt)
        for tool in ("Task", "Agent", "TaskCreate", "TaskUpdate", "SendMessage"):
            self.assertIn(tool, CLAUDE_DENY_TOOLS)


class SummarizeCall(unittest.TestCase):
    def test_maps_envelope_fields_and_keeps_timestamps(self):
        call = do_call("p", "sonnet", {}, ".", run=fake_run())
        s = summarize_call(call)
        self.assertEqual(s["cost_usd"], 0.01)
        self.assertEqual(s["duration_api_ms"], 800)
        self.assertEqual(s["usage"]["output_tokens"], 7)
        self.assertEqual(s["timestamps"], call["timestamps"])
        self.assertFalse(s["retried"])
        self.assertIsNone(s["error"])

    def test_error_call_summarizes_with_null_envelope_fields(self):
        call = do_call("p", "sonnet", {}, ".", run=fake_run(returncode=1))
        s = summarize_call(call)
        self.assertIsNone(s["cost_usd"])
        self.assertIsNone(s["usage"])
        self.assertIn("nonzero exit", s["error"])
        self.assertIn("start", s["timestamps"])


    def test_a_substituted_model_is_an_error_cell(self):
        call = do_call("p", "claude-opus-5-5", {}, ".", run=fake_run())
        call["envelope"]["modelUsage"] = {"claude-haiku-4-5": {}}
        s = summarize_call(call, requested_model="claude-opus-5-5")
        self.assertIn("envelope served ['claude-haiku-4-5']", s["error"])
        call["envelope"]["modelUsage"] = {"claude-opus-5-5": {}}
        self.assertIsNone(summarize_call(call, requested_model="claude-opus-5-5")["error"])
        self.assertIsNone(summarize_call(call, requested_model="opus")["error"])  # alias: unchecked

    def test_a_reply_at_the_output_cap_is_an_error_cell(self):
        call = do_call("p", "sonnet", {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": "32000"}, ".", run=fake_run())
        threshold = 32000 * CAP_HIT_FRACTION
        call["envelope"]["usage"]["output_tokens"] = math.ceil(threshold)  # partial capture
        self.assertIn("32000-token cap", summarize_call(call)["error"])
        call["envelope"]["usage"]["output_tokens"] = math.ceil(threshold) - 1
        self.assertIsNone(summarize_call(call)["error"])

    def test_no_cap_in_env_means_no_cap_check(self):
        call = do_call("p", "sonnet", {}, ".", run=fake_run())
        call["envelope"]["usage"]["output_tokens"] = 10 ** 6
        self.assertIsNone(summarize_call(call)["error"])


class NeutralCwd(unittest.TestCase):
    def test_creates_empty_scratch_dir(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            cwd = neutral_cwd(td)
            self.assertTrue(os.path.isdir(cwd))
            self.assertEqual(os.listdir(cwd), [])
            os.rmdir(cwd)

    def test_outside_checkout_even_when_outdir_is_inside(self):
        # The defect this pins: callers pass an outputs dir INSIDE the repo; a cwd nested under
        # it auto-discovers the repo's CLAUDE.md into every arm.
        repo = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        cwd = os.path.realpath(neutral_cwd(os.path.join(repo, "benchmarks", "x", "outputs")))
        try:
            self.assertFalse(cwd.startswith(repo + os.sep), cwd)
        finally:
            os.rmdir(cwd)


class CarveOut(unittest.TestCase):
    """ADR 0052 carve-out: allow= removes named tools from the deny flags; unknown names error."""

    def captured_cmd(self, **kwargs):
        seen = {}

        def run(cmd, **rkw):
            seen["cmd"] = cmd
            return SimpleNamespace(returncode=0, stdout=json.dumps(ENVELOPE), stderr="")

        do_call("p", "sonnet", {}, ".", run=run, **kwargs)
        return seen["cmd"]

    def test_default_denies_everything(self):
        cmd = self.captured_cmd()
        denied = cmd[cmd.index("--disallowedTools") + 1:]
        self.assertEqual(denied, list(CLAUDE_DENY_TOOLS))

    def test_allow_removes_exactly_those_tools(self):
        cmd = self.captured_cmd(allow=("Read", "Grep", "Glob", "Bash"))
        denied = set(cmd[cmd.index("--disallowedTools") + 1:])
        self.assertEqual(denied, set(CLAUDE_DENY_TOOLS) - {"Read", "Grep", "Glob", "Bash"})
        self.assertIn("Task", denied)

    def test_unknown_allow_name_raises(self):
        with self.assertRaises(ValueError):
            do_call("p", "sonnet", {}, ".", run=fake_run(), allow=("NotATool",))

    def test_extra_args_appended_after_deny(self):
        cmd = self.captured_cmd(extra_args=("--append-system-prompt", "SP"))
        self.assertEqual(cmd[-2:], ["--append-system-prompt", "SP"])
        self.assertLess(cmd.index("--disallowedTools"), cmd.index("--append-system-prompt"))


class FreshCopyAndCapture(unittest.TestCase):
    """Per-cell fresh-copy hermetics + every-arm artifact capture (#191 / the armd lesson)."""

    def bundle(self, td):
        import pathlib
        src = pathlib.Path(td, "src")
        (src / "docs").mkdir(parents=True)
        (src / "docs" / "existing.md").write_text("pre-existing corpus file")
        (src / "data.txt").write_text("payload")
        return src

    def test_fresh_copy_is_private_and_complete(self):
        import pathlib
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            src = self.bundle(td)
            work = fresh_copy(src)
            try:
                self.assertNotEqual(str(src), work)
                self.assertEqual(pathlib.Path(work, "data.txt").read_text(), "payload")
                pathlib.Path(work, "data.txt").write_text("mutated")
                self.assertEqual((src / "data.txt").read_text(), "payload")
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def test_fresh_copy_name_does_not_leak_cell(self):
        # A subject can read its cwd; the dir name must not carry the scenario/arm/rep tag.
        import os.path
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            src = self.bundle(td)
            work = fresh_copy(src, "S1-C-r1")
            try:
                self.assertNotIn("S1", os.path.basename(work))
                self.assertNotIn("-C-", os.path.basename(work))
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def test_capture_only_cell_created_files(self):
        import pathlib
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            src = self.bundle(td)
            work = fresh_copy(src)
            try:
                pathlib.Path(work, "docs", "decision.md").write_text("the cell's artifact")
                got = capture_artifacts(work, src)
                self.assertEqual(list(got), [os.path.join("docs", "decision.md")])
                self.assertEqual(got[os.path.join("docs", "decision.md")], "the cell's artifact")
            finally:
                shutil.rmtree(work, ignore_errors=True)


def py_call(code, prompt):
    """do_call over real pipes, with this Python running `code` as the CLI."""
    import sys
    real = subprocess.run
    return do_call(prompt, "sonnet", dict(os.environ), ".",
                   run=lambda cmd, **kw: real([sys.executable, "-c", code], **kw))


class OutsideReview(unittest.TestCase):
    """Outside review, December 2026."""

    def test_a_failed_result_at_exit_zero_is_an_error_not_a_reply(self):
        for env in ({"type": "result", "subtype": "error_during_execution", "is_error": True,
                     "result": "FAILED", "total_cost_usd": 0.2},
                    {"type": "result", "total_cost_usd": 0.2}, {"type": "result", "result": 3}):
            call = do_call("p", "sonnet", {}, ".", run=fake_run(stdout=json.dumps(env)))
            self.assertTrue(call["error"], env)
            self.assertEqual(call["response"], "")
            self.assertEqual(call["envelope"], env)  # it was billed: the cost stays on record
        call = do_call("p", "sonnet", {}, ".",
                       run=fake_run(stdout=json.dumps({"type": "result", "result": ""})))
        self.assertIsNone(call["error"])             # an empty reply is a reply

    def test_the_prompt_bytes_reach_the_cli_unchanged(self):
        code = ("import sys, json; print(json.dumps({'type': 'result', "
                "'result': sys.stdin.buffer.read().hex()}))")
        call = py_call(code, "A\nB\r\nC\rD \u2192")
        self.assertEqual(bytes.fromhex(call["response"]), "A\nB\r\nC\rD \u2192".encode("utf-8"))

    def test_bytes_that_are_not_utf8_never_escape_as_an_exception(self):
        ok = ("import sys; sys.stderr.buffer.write(b'\\xff'); "
              "print('{\"type\":\"result\",\"result\":\"OK\"}')")
        self.assertEqual(py_call(ok, "p")["response"], "OK")      # stderr is only ever quoted
        bad = "import sys; sys.stdout.buffer.write(b'{\"type\":\"result\",\"result\":\"\\xff\"}')"
        self.assertIn("UTF-8", py_call(bad, "p")["error"])
        self.assertIn("UTF-8", py_call(ok, "lone \ud800")["error"])

    def test_a_cli_that_does_not_start_is_an_error_record(self):
        def gone(cmd, **kw):
            raise FileNotFoundError("claude")
        self.assertIn("did not launch", do_call("p", "sonnet", {}, ".", run=gone)["error"])

    def test_the_cli_is_the_one_on_the_calls_own_path(self):
        # Windows searches the PARENT's PATH for a bare name, so build_env's PATH was ignored.
        import tempfile
        seen = []

        def run(cmd, **kw):
            seen.append(cmd)
            return SimpleNamespace(returncode=0, stdout=json.dumps(ENVELOPE), stderr="")
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "claude.exe" if os.name == "nt" else "claude")
            open(exe, "w").close()
            os.chmod(exe, 0o755)
            do_call("p", "sonnet", {"PATH": d}, ".", run=run)
            self.assertTrue(os.path.exists(seen[0][0]) and os.path.samefile(seen[0][0], exe),
                            seen[0][0])

    def test_a_temp_dir_below_project_instructions_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as proj:
            tmp = os.path.join(proj, "a", "tmp")
            os.makedirs(tmp)
            open(os.path.join(proj, "CLAUDE.md"), "w").close()
            with unittest.mock.patch.object(tempfile, "tempdir", tmp):
                with self.assertRaises(RuntimeError) as e:
                    neutral_cwd("x")
            self.assertIn("CLAUDE.md", str(e.exception))
            self.assertIn("TMPDIR", str(e.exception))
            self.assertEqual(os.listdir(tmp), [])

    def test_a_link_out_of_the_private_copy_is_refused(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src")
            os.makedirs(src)
            open(os.path.join(src, "data.txt"), "w").close()
            try:
                os.symlink("data.txt", os.path.join(src, "inside"))
            except OSError:
                self.skipTest("this Windows account may not create symbolic links")
            shutil.rmtree(fresh_copy(src))      # a relative link inside is fine
            os.symlink(os.path.join(src, "data.txt"), os.path.join(src, "outside"))
            with self.assertRaises(ValueError) as e:
                fresh_copy(src)
            self.assertIn("outside", str(e.exception))

    def test_a_captured_file_is_whole_and_exact_or_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as work:
            text = "A\r\nB\rC\u2192" + "x" * 30000
            with open(os.path.join(work, "a.md"), "wb") as f:
                f.write(text.encode("utf-8"))
            self.assertEqual(capture_artifacts(work, src) == {"a.md": text}, True)
            cut = capture_artifacts(work, src, limit=10)["a.md"]
            self.assertIn("cut at 10 of %d characters" % len(text), cut)   # never a silent cut
            with open(os.path.join(work, "b.md"), "wb") as f:
                f.write(b"ok \xff")
            with self.assertRaises(ValueError) as e:
                capture_artifacts(work, src)
            self.assertIn("b.md", str(e.exception))


if __name__ == "__main__":
    unittest.main()
