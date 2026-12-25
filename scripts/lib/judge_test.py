#!/usr/bin/env python3
"""Decision-logic tests for judge.py pure helpers (no CLI/network)."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(__file__))
import judge  # noqa: E402


def _which(available):
    """Stub for shutil.which: returns a fake path iff the name is in `available`."""
    return lambda name: ("/usr/bin/" + name) if name in available else None


def _no_probe(j):
    """Stub probe: every backend answers (no CLI call)."""


def _probe_failing(*names):
    """Stub probe: the named backends do not answer, every other one does."""
    def probe(j):
        for n in names:
            if isinstance(j, judge.BACKENDS[n]["cls"]):
                raise judge.JudgeUnreachable(f"{n} exit 1: Not signed in")
    return probe


NON_ASCII_PROMPT = "grade a \u2192 b, caf\u00e9"   # an arrow: not encodable in cp1252

# A stub judge CLI, ASCII source. Reads and writes UTF-8 BYTES, so the test measures the pipes
# judge.py opened and not this stub's own platform default.
STUB_JUDGE = r'''
import json, sys
argv = sys.argv[1:]
out = sys.stdout.buffer
if "--prompt-file" in argv:                       # grok
    with open(argv[argv.index("--prompt-file") + 1], encoding="utf-8") as f:
        prompt = f.read()
    reply = json.dumps({"modelUsage": {"grok-4.5": {}},
                        "structuredOutput": {"prompt": prompt, "quote": "\u201d"}},
                       ensure_ascii=False)
elif "--available-tools=sql" in argv:             # copilot
    prompt = argv[argv.index("-p") + 1]
    answer = json.dumps({"prompt": prompt, "quote": "\u201d"}, ensure_ascii=False)
    reply = "\n".join(json.dumps(e, ensure_ascii=False) for e in (
        {"type": "session.auto_mode_resolved", "data": {"chosenModel": "gpt-5-mini"}},
        {"type": "assistant.message", "data": {"content": answer}}))
elif "--strict-mcp-config" in argv:               # claude: prompt on stdin, stream of events
    prompt = sys.stdin.buffer.read().decode("utf-8")
    answer = json.dumps({"prompt": prompt, "quote": "\u201d"}, ensure_ascii=False)
    reply = json.dumps({"type": "result", "result": answer, "total_cost_usd": 0.0,
                        "usage": {"input_tokens": 1}, "modelUsage": {"claude-opus-5-5": {}}},
                       ensure_ascii=False)
else:                                             # command: prompt on stdin
    prompt = sys.stdin.buffer.read().decode("utf-8")
    reply = json.dumps({"prompt": prompt, "quote": "\u201d"}, ensure_ascii=False)
if "--bad-bytes" in argv or "--bad-bytes" in prompt:
    out.write(b"\xff\xfe not json")
else:
    out.write(reply.encode("utf-8"))
'''


class TestJudge(unittest.TestCase):
    def test_met_map_extracts_bools_by_id(self):
        v = {"expectations": [{"id": 1, "met": True, "why": "x"}, {"id": 2, "met": False, "why": "y"}]}
        self.assertEqual(judge.met_map(v, 2), {1: True, 2: False})
        self.assertEqual(judge.met_map(v), {1: True, 2: False})

    def test_met_map_strict_refuses_every_reply_that_is_not_a_grade(self):
        # Each of these scored as a real all-false (or, for "false", a TRUE) grade with 0 errors.
        bad = [{}, [], "x", {"expectations": []},
               {"expectations": [{"id": 1, "met": True}]},                       # partial
               {"expectations": [{"id": "1", "met": True}, {"id": "2", "met": True}]},
               {"expectations": [{"id": 1, "met": "false"}, {"id": 2, "met": True}]},
               {"expectations": [{"id": 1, "met": True}, {"id": 1, "met": True}]},  # dup id
               {"expectations": [{"id": 1, "met": True}, {"id": 3, "met": True}]},
               {"expectations": [{"id": 1, "met": 1}, {"id": 2, "met": True}]}]
        for v in bad:
            with self.assertRaises(judge.JudgeError, msg=repr(v)):
                judge.met_map(v, 2)

    def test_met_map_legacy_form_counts_only_literal_true(self):
        # Frozen dated-dir callers pass no n; they keep running, but a string is never met.
        self.assertEqual(judge.met_map({}), {})
        self.assertEqual(judge.met_map({"expectations": [{"id": 1, "met": "false"}]}), {1: False})

    def test_strip_fence_plain_json(self):
        self.assertEqual(judge.strip_json_fence('{"a": 1}'), '{"a": 1}')

    def test_strip_fence_json_block(self):
        s = 'Here you go:\n```json\n{"a": 1}\n```\ndone'
        self.assertEqual(judge.strip_json_fence(s), '{"a": 1}')

    def test_strip_fence_bare_block(self):
        self.assertEqual(judge.strip_json_fence("```\n[1,2]\n```"), "[1,2]")

    def test_make_judge_dispatch_and_names(self):
        # inject availability so this passes regardless of which CLIs the CI runner has
        both = _which({"grok", "claude"})
        self.assertEqual(judge.make_judge("grok", which=both, probe=_no_probe).name, "grok-4.5")
        self.assertEqual(judge.make_judge("claude", which=both, probe=_no_probe).name, "claude-opus-4-8")

    def test_auto_prefers_grok_cross_family(self):
        r, note = judge.resolve_judge("auto", which=_which({"grok", "claude"}))
        self.assertEqual(r, "grok")
        self.assertIsNone(note)

    def test_auto_falls_back_to_claude_with_caveat(self):
        r, note = judge.resolve_judge("auto", which=_which({"claude"}))
        self.assertEqual(r, "claude")
        self.assertIn("SAME-FAMILY", note)

    def test_auto_none_available_errors(self):
        with self.assertRaises(judge.JudgeError):
            judge.resolve_judge("auto", which=_which(set()))

    def test_explicit_grok_missing_errors_with_remedy(self):
        with self.assertRaises(judge.JudgeError) as cm:
            judge.resolve_judge("grok", which=_which({"claude"}))
        self.assertIn("GROK_BIN", str(cm.exception))

    def test_make_judge_auto_fallback_sets_note(self):
        j = judge.make_judge("auto", which=_which({"claude"}), probe=_no_probe)
        self.assertEqual(j.name, "claude-opus-4-8")
        self.assertIn("SAME-FAMILY", j.fallback_note)

    def test_auto_skips_a_backend_that_fails_the_probe(self):
        j = judge.make_judge("auto", which=_which({"grok", "copilot", "claude"}),
                             probe=_probe_failing("grok"))
        self.assertEqual(j.backend, "copilot")
        self.assertIn("grok", j.fallback_note)
        self.assertNotIn("SAME-FAMILY", j.fallback_note)

    def test_auto_reaching_claude_after_skips_names_both_caveats(self):
        j = judge.make_judge("auto", which=_which({"grok", "copilot", "claude"}),
                             probe=_probe_failing("grok", "copilot"))
        self.assertEqual(j.backend, "claude")
        self.assertIn("copilot", j.fallback_note)
        self.assertIn("SAME-FAMILY", j.fallback_note)

    def test_auto_none_answering_raises(self):
        with self.assertRaises(judge.JudgeError) as cm:
            judge.make_judge("auto", which=_which({"grok", "claude"}),
                             probe=_probe_failing("grok", "claude"))
        self.assertIn("Not signed in", str(cm.exception))

    def test_explicit_judge_failing_probe_raises_not_substitutes(self):
        with self.assertRaises(judge.JudgeError) as cm:
            judge.make_judge("grok", which=_which({"grok", "copilot"}), probe=_probe_failing("grok"))
        self.assertIn("--judge grok", str(cm.exception))

    def test_probe_fails_only_on_no_answer(self):
        class Fake:
            def __init__(self, exc): self.exc = exc
            def grade(self, prompt, schema): raise self.exc
        with self.assertRaises(judge.JudgeUnreachable):
            judge.probe(Fake(judge.JudgeUnreachable("exit 1")))
        # an answer grade() rejects (same-family routing, bad JSON) still proves reachability
        judge.probe(Fake(judge.JudgeError("routed to claude-haiku")))

    def test_missing_binary_is_unreachable(self):
        with self.assertRaises(judge.JudgeUnreachable):
            judge.GrokJudge(bin="/nonexistent/grok").grade("p", judge.PROBE_SCHEMA)
        with self.assertRaises(judge.JudgeUnreachable):
            judge.CopilotJudge(bin="/nonexistent/copilot").grade("p", judge.PROBE_SCHEMA)
        with self.assertRaises(judge.JudgeUnreachable):
            judge.ClaudeJudge(bin="/nonexistent/claude").grade("p", judge.PROBE_SCHEMA)

    def test_grok_timeout_raises_judge_error(self):
        # A judge timeout must surface as JudgeError like every other grade() failure mode —
        # a raw subprocess.TimeoutExpired escaping killed a resumable grading pass (PR #219).
        from unittest.mock import patch
        j = judge.GrokJudge(bin="/usr/bin/grok", timeout=1)
        with patch.object(judge.subprocess, "run",
                          side_effect=judge.subprocess.TimeoutExpired(cmd="grok", timeout=1)):
            with self.assertRaises(judge.JudgeError) as ctx:
                j.grade("prompt", {"type": "object"})
        self.assertIn("timeout", str(ctx.exception))

    def test_claude_timeout_raises_judge_error(self):
        from unittest.mock import patch
        j = judge.ClaudeJudge(timeout=1)
        with patch.object(judge.subprocess, "run",
                          side_effect=judge.subprocess.TimeoutExpired(cmd="claude", timeout=1)):
            with self.assertRaises(judge.JudgeError) as ctx:
                j.grade("prompt", {"type": "object"})
        self.assertIn("timeout", str(ctx.exception))

    def _claude_call(self, model="opus", served=("claude-opus-5-5",), caller_env=None, **kw_judge):
        """Run one ClaudeJudge.grade against a stubbed subprocess.run; -> (judge, argv, kwargs).
        `caller_env` replaces the config-dir variables the caller's shell carries (none by
        default)."""
        import json as _j
        from unittest.mock import patch
        env = {"type": "result", "result": '{"expectations": []}', "total_cost_usd": 0.5,
               "usage": {"input_tokens": 10}, "modelUsage": {m: {} for m in served}}
        seen = {}

        def run(cmd, **kw):
            seen["cmd"], seen["kw"] = cmd, kw
            return type("R", (), {"returncode": 0, "stdout": _j.dumps(env), "stderr": ""})
        parent = {"CLAUDE_CODE_SESSION_ID": "parent", "CCR_TOKEN": "x", "CLAUDECODE": "1"}
        with patch.dict(os.environ, parent), patch.object(judge.subprocess, "run", run):
            for k in ("SKILL_BENCH_CONFIG_DIR", "CLAUDE_CONFIG_DIR"):
                os.environ.pop(k, None)
            os.environ.update(caller_env or {})
            j = judge.ClaudeJudge(model=model, **kw_judge)
            j.grade("prompt", {"type": "object"})
        return j, seen["cmd"], seen["kw"]

    def test_claude_judge_runs_isolated_from_the_parent_session_and_checkout(self):
        j, cmd, kw = self._claude_call()
        for k in ("CLAUDE_CODE_SESSION_ID", "CCR_TOKEN", "CLAUDECODE"):
            self.assertNotIn(k, kw["env"])
        repo = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        self.assertFalse(os.path.realpath(kw["cwd"]).startswith(repo + os.sep))
        self.assertEqual(os.listdir(kw["cwd"]), [])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        for flag in ("--disable-slash-commands", "--strict-mcp-config"):
            self.assertIn(flag, cmd)
        self.assertNotIn("prompt", " ".join(cmd))  # prompt on stdin, not argv
        self.assertIn(b"prompt", kw["input"])

    def test_claude_judge_uses_the_callers_login_not_the_repo_private_config_dir(self):
        # build_env's fallback ($HOME/issue30/claude-config) exists only on this repo's machine;
        # forced on an adopter it made every judge call exit 1 unauthenticated (24/24 NO-DATA).
        _, _, kw = self._claude_call()
        self.assertNotIn("CLAUDE_CONFIG_DIR", kw["env"])              # CLI default login
        _, _, kw = self._claude_call(caller_env={"CLAUDE_CONFIG_DIR": "/opt/cc-config"})
        self.assertEqual(kw["env"]["CLAUDE_CONFIG_DIR"], "/opt/cc-config")  # the caller's own

    def test_claude_judge_config_dir_is_explicit_arg_then_skill_bench_var(self):
        _, _, kw = self._claude_call(caller_env={"SKILL_BENCH_CONFIG_DIR": "/clean",
                                                 "CLAUDE_CONFIG_DIR": "/opt/cc-config"})
        self.assertEqual(kw["env"]["CLAUDE_CONFIG_DIR"], "/clean")
        _, _, kw = self._claude_call(caller_env={"SKILL_BENCH_CONFIG_DIR": "/clean"},
                                     config_dir="/empty")   # g8-shortfall/grade.py's form
        self.assertEqual(kw["env"]["CLAUDE_CONFIG_DIR"], "/empty")

    def test_claude_judge_reports_the_model_that_served_it_not_the_alias(self):
        j, _, _ = self._claude_call(served=("claude-opus-5-5",))
        self.assertEqual(j.name, "claude-opus-5-5")
        self.assertEqual(j.real_cost_usd, 0.5)
        self.assertGreater(j.cost_usd(), 0)  # unpriced served id falls back to the default row

    def test_claude_judge_pinned_model_refuses_a_different_server(self):
        with self.assertRaises(judge.JudgeError):
            self._claude_call(model="claude-opus-5-5", served=("claude-sonnet-5",))

    def _grok_returning(self, served):
        """A GrokJudge whose CLI envelope says `served` (a tuple of model ids) answered."""
        import json as _j
        from unittest.mock import patch
        env = {"structuredOutput": {"expectations": []}}
        if served is not None:
            env["modelUsage"] = {m: {} for m in served}
        r = type("R", (), {"returncode": 0, "stdout": _j.dumps(env), "stderr": ""})
        return judge.GrokJudge(bin="/usr/bin/grok"), patch.object(judge.subprocess, "run",
                                                                  return_value=r)

    def test_grok_runs_from_an_empty_cwd(self):
        j, p = self._grok_returning(("grok-4.5",))
        with p as run:
            j.grade("prompt", {"type": "object"})
        self.assertEqual(os.listdir(run.call_args.kwargs["cwd"]), [])

    def test_grok_sandbox_is_an_allow_list_not_the_no_op_deny_flag(self):
        j, p = self._grok_returning(("grok-4.5",))
        with p as run:
            j.grade("prompt", {"type": "object"})
        cmd = run.call_args.args[0]
        self.assertNotIn("--disallowed-tools", cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], judge.GROK_TOOLS)

    def test_grok_reports_the_model_that_served_it(self):
        j, p = self._grok_returning(("grok-4.5-build",))
        with p:
            self.assertEqual(j.grade("prompt", {"type": "object"}), {"expectations": []})
        self.assertEqual(j.name, "grok-4.5-build")

    def test_grok_refuses_a_grade_it_cannot_show_left_the_generator_family(self):
        # The model is not pinned: a grok call served by a Claude model (or naming none) was
        # reported as grok-4.5 and counted as an independent cross-family grade.
        for served in (("claude-opus-5-5",), ("grok-4.5", "claude-haiku-4.5"), ("house-7",),
                       (), None):
            j, p = self._grok_returning(served)
            with p:
                with self.assertRaises(judge.JudgeError, msg=repr(served)):
                    j.grade("prompt", {"type": "object"})
            self.assertEqual(j.name, "grok-4.5", "a refused call must not rename the judge")

    def test_cached_judge_carries_the_name_it_is_given_never_a_backend(self):
        self.assertEqual(judge.CachedJudge().name, "cached")
        self.assertEqual(judge.CachedJudge("claude-opus-4-8").name, "claude-opus-4-8")
        self.assertEqual(judge.CachedJudge().cost_usd(), 0.0)

    # --- cross-family generalization (#296): any family, verified per call ---

    def test_family_of_places_each_shipped_vendor(self):
        self.assertEqual(judge.family_of("claude-haiku-4.5"), "anthropic")
        self.assertEqual(judge.family_of("grok-4.5"), "xai")
        self.assertEqual(judge.family_of("gpt-5-mini"), "openai")
        self.assertEqual(judge.family_of("gemini-3.6-flash"), "google")
        self.assertEqual(judge.family_of("kimi-k2.7-code"), "moonshot")

    def test_family_of_places_local_open_weight_models(self):
        for model, fam in (("mistral-7b", "mistral"), ("qwen3:32b", "alibaba"),
                           ("deepseek-r1:14b", "deepseek"), ("phi4-mini", "microsoft"),
                           ("gemma3:27b", "google"), ("llama3.3:70b", "meta"),
                           ("ollama/mistral-small", "mistral")):
            with self.subTest(model):
                self.assertEqual(judge.family_of(model), fam)
        self.assertEqual(judge.family_of("ollama-default"), "unknown")  # the runner is not a model

    def test_family_of_unplaceable_is_unknown_not_foreign(self):
        self.assertEqual(judge.family_of("house-model-7"), "unknown")
        self.assertEqual(judge.family_of(None), "unknown")

    def test_parse_copilot_jsonl_reads_answer_and_router_choice(self):
        import json as _j
        out = "\n".join([
            "noise that is not json",
            _j.dumps({"type": "model.call_start", "data": {"model": "placeholder"}}),
            _j.dumps({"type": "session.auto_mode_resolved", "data": {"chosenModel": "gpt-5-mini"}}),
            _j.dumps({"type": "assistant.message", "data": {"content": '{"expectations": []}'}}),
        ])
        text, model = judge.parse_copilot_jsonl(out)
        self.assertEqual(model, "gpt-5-mini")
        self.assertEqual(text, '{"expectations": []}')

    def _copilot_returning(self, model, content='{"expectations": []}'):
        """A CopilotJudge whose CLI answers with `model` — the router choice is the variable."""
        import json as _j
        from unittest.mock import patch
        out = "\n".join([
            _j.dumps({"type": "session.auto_mode_resolved", "data": {"chosenModel": model}}),
            _j.dumps({"type": "assistant.message", "data": {"content": content}}),
        ]) if model else _j.dumps({"type": "assistant.message", "data": {"content": content}})
        j = judge.CopilotJudge(bin="/usr/bin/copilot", env={})
        return j, patch.object(judge.subprocess, "run",
                               return_value=type("R", (), {"returncode": 0, "stdout": out, "stderr": ""}))

    def test_copilot_refuses_a_grade_its_router_sent_back_to_the_generator_family(self):
        # `auto` picks per call and its candidate set includes Claude — a silent same-family grade
        # would report the self-preference confound as an independent measurement.
        j, p = self._copilot_returning("claude-haiku-4.5")
        with p:
            with self.assertRaises(judge.JudgeError) as ctx:
                j.grade("prompt", {"type": "object"})
        self.assertIn("generator's own family", str(ctx.exception))

    def test_copilot_refuses_when_no_placeable_model_is_named(self):
        j, p = self._copilot_returning(None)
        with p:
            with self.assertRaises(judge.JudgeError):
                j.grade("prompt", {"type": "object"})

    def test_copilot_sandbox_is_an_explicit_allow_list(self):
        j, p = self._copilot_returning("gpt-5-mini")
        with p as run:
            j.grade("prompt", {"type": "object"})
        cmd = run.call_args.args[0]
        self.assertIn("--available-tools=sql", cmd)
        self.assertNotIn("--available-tools", cmd)

    def test_copilot_grades_when_the_router_stayed_cross_family(self):
        j, p = self._copilot_returning("gpt-5-mini")
        with p:
            self.assertEqual(j.grade("prompt", {"type": "object"}), {"expectations": []})
        self.assertEqual(j.last_model, "gpt-5-mini")

    def test_command_judge_needs_a_command(self):
        with self.assertRaises(judge.JudgeError) as ctx:
            judge.CommandJudge(env={})
        self.assertIn("SKILL_BENCH_JUDGE_CMD", str(ctx.exception))

    def test_command_judge_needs_a_declared_cross_family_model(self):
        # Unnamed or same-family: the report could not state whose judgement it carries.
        for model in (None, "claude-opus-5"):
            env = {"SKILL_BENCH_JUDGE_CMD": "my-llm"}
            if model:
                env["SKILL_BENCH_JUDGE_MODEL"] = model
            with self.assertRaises(judge.JudgeError) as ctx:
                judge.CommandJudge(env=env)
            self.assertIn("SKILL_BENCH_JUDGE_MODEL", str(ctx.exception))

    def test_command_judge_accepts_a_declared_foreign_model_and_names_the_run_after_it(self):
        j = judge.CommandJudge(env={"SKILL_BENCH_JUDGE_CMD": "my-llm",
                                    "SKILL_BENCH_JUDGE_MODEL": "gemini-3.6-flash"})
        self.assertEqual(j.name, "gemini-3.6-flash")

    def test_parse_reply_keeps_a_fence_quoted_inside_valid_json(self):
        self.assertEqual(judge.parse_reply('{"r": "```json\\n{}\\n```"}', "x"),
                         {"r": "```json\n{}\n```"})
        self.assertEqual(judge.parse_reply('```json\n{"a": 1}\n```', "x"), {"a": 1})

    def test_every_backend_raises_judge_error_on_a_non_json_reply(self):
        # A bare json.loads leaked JSONDecodeError past callers promised JudgeError only, and
        # killed the 29-Jul assay's first claude pass at cell 18 of 30.
        import json as _j
        from unittest.mock import patch
        bad = "Sorry, I can't grade this. tail-marker"

        def ok(stdout):
            return type("R", (), {"returncode": 0, "stdout": stdout, "stderr": ""})
        claude_env = _j.dumps({"type": "result", "result": bad,
                               "modelUsage": {"claude-opus-5-5": {}}})
        copilot_out = "\n".join([
            _j.dumps({"type": "session.auto_mode_resolved", "data": {"chosenModel": "gpt-5-mini"}}),
            _j.dumps({"type": "assistant.message", "data": {"content": bad}})])
        cases = [
            ("grok", judge.GrokJudge(bin="/usr/bin/grok"), ok(bad)),
            ("claude", judge.ClaudeJudge(), ok(claude_env)),
            ("copilot", judge.CopilotJudge(bin="/usr/bin/copilot", env={}), ok(copilot_out)),
            ("command", judge.CommandJudge(env={"SKILL_BENCH_JUDGE_CMD": "my-llm",
                                                "SKILL_BENCH_JUDGE_MODEL": "gemini-3.6-flash"}),
             ok(bad)),
        ]
        for name, j, r in cases:
            with patch.object(judge.subprocess, "run", return_value=r), \
                    patch.object(judge.proc, "run", return_value=r):
                with self.assertRaises(judge.JudgeError, msg=name) as ctx:
                    j.grade("prompt", {"type": "object"})
            self.assertNotIsInstance(ctx.exception, judge.JudgeUnreachable, name)
            self.assertIn("tail-marker", str(ctx.exception), name)

    # --- real pipes: every judge speaks UTF-8 whatever the platform encoding is ---

    def _stub_judge(self):
        """Path of a stub judge CLI (a Python file, started as [sys.executable, stub], never by a
        #! line). It answers in UTF-8 bytes and echoes the prompt it was handed, in the shape of
        whichever backend's argv it sees."""
        import tempfile
        d = tempfile.mkdtemp(prefix="judge-stub-")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        stub = os.path.join(d, "stub_judge.py")
        with open(stub, "w", encoding="utf-8") as f:
            f.write(STUB_JUDGE)
        return stub

    def _started_with_python(self, stub):
        """Patch: the judge's own subprocess.run call (its pipes, encoding and all) starts the
        stub with this Python in place of the backend's binary."""
        import subprocess
        from unittest.mock import patch
        real = subprocess.run

        def run(cmd, **kw):
            return real([sys.executable, stub] + list(cmd[1:]), **kw)
        return patch.object(judge.subprocess, "run", run)

    def _command_judge(self, *stub_args):
        import shlex, subprocess
        argv = [sys.executable, self._stub_judge(), *stub_args]
        cmd = subprocess.list2cmdline(argv) if os.name == "nt" else " ".join(map(shlex.quote, argv))
        return judge.CommandJudge(env={"SKILL_BENCH_JUDGE_CMD": cmd,
                                       "SKILL_BENCH_JUDGE_MODEL": "gemini-3.6-flash"})

    def test_command_judge_pipes_are_utf8_both_ways(self):
        # Windows: the reply's right curly quote (UTF-8 byte 0x9D) killed the cp1252 reader
        # thread, stdout came back empty and every cell read "judge command reply is not JSON".
        got = self._command_judge().grade(NON_ASCII_PROMPT, {"type": "object"})
        self.assertEqual(got["quote"], "\u201d")
        self.assertIn(NON_ASCII_PROMPT, got["prompt"])

    def test_grok_prompt_file_and_reply_are_utf8(self):
        # Windows: the prompt file was written in cp1252, so a task holding an arrow raised
        # UnicodeEncodeError (not a JudgeError) after the generations were paid for.
        j = judge.GrokJudge(bin="/usr/bin/grok")
        with self._started_with_python(self._stub_judge()):
            got = j.grade(NON_ASCII_PROMPT, {"type": "object"})
        self.assertEqual(got, {"prompt": NON_ASCII_PROMPT, "quote": "\u201d"})

    def test_copilot_reply_is_read_as_utf8(self):
        j = judge.CopilotJudge(bin="/usr/bin/copilot", env={})
        with self._started_with_python(self._stub_judge()):
            got = j.grade(NON_ASCII_PROMPT, {"type": "object"})
        self.assertEqual(got["quote"], "\u201d")
        self.assertIn(NON_ASCII_PROMPT, got["prompt"])

    def test_claude_prompt_and_reply_are_utf8(self):
        # Windows: guarded_run opened the pipes in cp1252, so a prompt holding an arrow raised
        # UnicodeEncodeError (not a JudgeError) and a reply holding a right curly quote (UTF-8
        # byte 0x9D) came back empty.
        j = judge.ClaudeJudge(bin="/nonexistent/claude")
        with self._started_with_python(self._stub_judge()):
            got = j.grade(NON_ASCII_PROMPT, {"type": "object"})
        self.assertEqual(got["quote"], "\u201d")
        self.assertIn(NON_ASCII_PROMPT, got["prompt"])

    def test_a_reply_that_is_not_utf8_is_a_judge_error_not_a_crash(self):
        # Linux and macOS: a strict decode raised UnicodeDecodeError out of grade().
        with self.assertRaises(judge.JudgeError) as ctx:
            self._command_judge("--bad-bytes").grade("prompt", {"type": "object"})
        self.assertNotIsInstance(ctx.exception, judge.JudgeUnreachable)
        j = judge.GrokJudge(bin="/usr/bin/grok")
        with self._started_with_python(self._stub_judge()):
            with self.assertRaises(judge.JudgeError):
                j.grade("prompt --bad-bytes", {"type": "object"})

    def test_claude_judge_starts_the_program_found_on_the_calls_own_path(self):
        # Windows starts a bare "claude" by searching the PARENT's PATH for claude.exe only: the
        # call's own PATH (build_env's) was ignored and an npm claude.cmd was never launched.
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "claude.cmd" if os.name == "nt" else "claude")
            with open(exe, "w") as f:
                f.write("never started: subprocess.run is stubbed\n")
            os.chmod(exe, 0o755)
            env = {"PATH": d, "CLAUDE_CONFIG_DIR": "x"}
            with patch.object(judge, "build_env", lambda effort: dict(env)):
                _, cmd, _ = self._claude_call()
            self.assertTrue(os.path.samefile(cmd[0], exe), cmd[0])
        _, cmd, _ = self._claude_call(bin="/nonexistent/claude")
        self.assertEqual(cmd[0], "/nonexistent/claude")   # an explicit path is passed through

    def test_auto_prefers_the_adopter_configured_judge_over_a_discovered_cli(self):
        r, note = judge.resolve_judge("auto", which=_which({"grok", "claude"}),
                                      env={"SKILL_BENCH_JUDGE_CMD": "my-llm"})
        self.assertEqual((r, note), ("command", None))

    def test_auto_reaches_copilot_when_it_is_the_only_cross_family_cli(self):
        r, note = judge.resolve_judge("auto", which=_which({"copilot", "claude"}), env={})
        self.assertEqual((r, note), ("copilot", None))

    def test_auto_falls_back_to_claude_with_a_note_naming_every_way_to_restore_independence(self):
        r, note = judge.resolve_judge("auto", which=_which({"claude"}), env={})
        self.assertEqual(r, "claude")
        self.assertIn("SAME-FAMILY", note)
        self.assertIn("SKILL_BENCH_JUDGE_CMD", note)

    def test_an_explicit_unavailable_judge_names_its_own_remedy(self):
        with self.assertRaises(judge.JudgeError) as ctx:
            judge.resolve_judge("copilot", which=_which({"claude"}), env={})
        self.assertIn("COPILOT_BIN", str(ctx.exception))


class OutsideReview(unittest.TestCase):
    """Outside review, December 2026."""
    _stub_judge = TestJudge._stub_judge
    _started_with_python = TestJudge._started_with_python
    _command_judge = TestJudge._command_judge

    def _judges(self):
        return (("command", self._command_judge(), None),
                ("grok", judge.GrokJudge(bin="/usr/bin/grok"), self._stub_judge()),
                ("claude", judge.ClaudeJudge(bin="/nonexistent/claude"), self._stub_judge()),
                ("copilot", judge.CopilotJudge(bin="/usr/bin/copilot", env={}), self._stub_judge()))

    def test_every_judge_gets_the_prompts_line_ends_unchanged(self):
        # Windows text mode turned "\n" into "\r\n" on the way to the judge.
        import contextlib
        exact = STUB_JUDGE.replace('encoding="utf-8")', 'encoding="utf-8", newline="")')
        self.assertNotEqual(exact, STUB_JUDGE)
        for name, j, stub in self._judges():
            if stub:
                with open(stub, "w", encoding="utf-8") as f:
                    f.write(exact)
            with self.subTest(name), (self._started_with_python(stub) if stub
                                      else contextlib.nullcontext()):
                got = j.grade("A\nB\r\nC", {"type": "object"})
                self.assertTrue(got["prompt"].startswith("A\nB\r\nC"), ascii(got["prompt"][:12]))

    def test_a_reply_with_no_utf8_form_is_a_judge_error_not_a_question_mark(self):
        import contextlib
        for name, j, stub in self._judges():
            with self.subTest(name), (self._started_with_python(stub) if stub
                                      else contextlib.nullcontext()):
                with self.assertRaises(judge.JudgeError):
                    j.grade("reply: \ud800", {"type": "object"})

    def test_a_nul_in_the_prompt_is_a_judge_error_for_copilot(self):
        j = judge.CopilotJudge(bin=sys.executable, env={})
        with self.assertRaises(judge.JudgeError):
            j.grade("a\0b", {"type": "object"})

    def test_grok_keeps_its_own_result_when_the_prompt_file_is_already_gone(self):
        j, stub = judge.GrokJudge(bin="/usr/bin/grok"), self._stub_judge()
        with open(stub, "a", encoding="utf-8") as f:
            f.write('\nimport os; os.unlink(argv[argv.index("--prompt-file") + 1])\n')
        with self._started_with_python(stub):
            self.assertEqual(j.grade("p", {"type": "object"})["prompt"], "p")

    def test_copilot_events_are_split_on_line_feeds_only_and_odd_ones_skipped(self):
        out = ('{"type":"x","data":[1]}\n{"type":"x","data":{"model":"gpt-5"},"n":%s}\n' % ("1" * 5000)
               + '{"type":"a","data":{"chosenModel":"gpt-5"}}\n'
               + '{"type":"assistant.message","data":{"content":"a\u2028b"}}\n')
        self.assertEqual(judge.parse_copilot_jsonl(out), ("a\u2028b", "gpt-5"))

    def test_copilot_is_attributed_to_the_model_that_wrote_the_answer(self):
        out = ('{"type":"session.start","data":{"model":"gpt-5"}}\n'
               '{"type":"assistant.message","data":{"model":"claude-opus-4-8","content":"{}"}}\n')
        self.assertEqual(judge.parse_copilot_jsonl(out)[1], "claude-opus-4-8")

    def test_a_reply_json_cannot_hold_is_a_judge_error(self):
        for text in ("[" * 200000, "1" * 5000):
            with self.assertRaises(judge.JudgeError):
                judge.met_map(judge.parse_reply(text, "x"), 1)

    def test_a_command_judge_that_times_out_returns_on_time(self):
        # Windows: the shell was killed, its child kept the pipes open and the call waited for it.
        import shlex, subprocess, time
        argv = [sys.executable, "-c", "import time; time.sleep(12)"]
        cmd = subprocess.list2cmdline(argv) if os.name == "nt" else " ".join(map(shlex.quote, argv))
        j = judge.CommandJudge(timeout=1.5, env={"SKILL_BENCH_JUDGE_CMD": cmd,
                                                 "SKILL_BENCH_JUDGE_MODEL": "gpt-5"})
        start = time.monotonic()
        with self.assertRaises(judge.JudgeUnreachable):
            j.grade("p", {"type": "object"})
        self.assertLess(time.monotonic() - start, 9)


if __name__ == "__main__":
    unittest.main()
