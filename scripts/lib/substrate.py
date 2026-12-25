#!/usr/bin/env python3
"""Execution substrate adapters for experiment-design (ADR 0055).

The bench layer (arms, blind grading, prosecutor, cross-family judge, cost gate, pre-registration)
is the in-repo asset. GENERATION — running each prompt under each arm — is rented: promptfoo drives
the matrix + observability + CI regression gating; the models stay ours via `exec` providers. A
native fallback ships for environments without promptfoo. Stdlib only (JSON config, not YAML).

A Substrate.run(prompts, arms) -> list of {"prompt_id","arm","output"}, where an Arm is
  {"name": "C", "cmd": [argv...]}  and the prompt text is fed on stdin. A native row whose call
  failed (nonzero exit, envelope is_error, timeout, unlaunchable argv, a reply or prompt that is
  not UTF-8) — or a promptfoo row with a
  response error, success false, or no output — also carries "error": it is not an output.
The bench layer then normalizes + grades those outputs with judge.py / benchstats.py.
"""
import json, os, shlex, shutil, stat, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

import proc
from hermetic_driver import detached_env, neutral_cwd
from usage_guard import envelope_error


def arm_env():
    """The caller's environment minus the parent Claude Code session (an arm run inside one
    inherited its session id — hangs, exit 1 — plus synced skills and reminders), via
    hermetic_driver.detached_env. No hermetic overrides: an arm keeps the caller's PATH and own
    login, including a CLAUDE_CONFIG_DIR the caller set themselves."""
    env = detached_env()
    if "CLAUDE_CONFIG_DIR" in os.environ:
        env["CLAUDE_CONFIG_DIR"] = os.environ["CLAUDE_CONFIG_DIR"]
    return env


def build_promptfoo_config(prompts, providers):
    """Emit a promptfoo config (JSON; promptfoo reads .json configs). `providers` is
    [{"name": label, "exec": <shell command>}] — each becomes an `exec` provider so generation goes
    through our own CLI calls; promptfoo owns the matrix, not the model. prompt_id rides in vars so
    it is echoed back per result row (robust across promptfoo versions). Pure (no fs)."""
    return {
        "description": "experiment-design generation matrix",
        "prompts": ["{{text}}"],
        "providers": [{"id": "exec: " + p["exec"], "label": p["name"]} for p in providers],
        "tests": [{"vars": {"text": t, "prompt_id": i}} for i, t in enumerate(prompts)],
    }


# Keys a CLI's own envelope carries and a document a task asks for hardly ever does.
ENVELOPE_MARKS = ("is_error", "modelUsage", "stopReason")
REPLY_FIELDS = ("result", "text", "structuredOutput", "structured_output")


def cli_envelope(s, argv=()):
    """The JSON envelope a CLI wrapped a reply in, or None when `s` is the reply itself. An object
    counts only when the arm asked for JSON output (`argv`) or it carries a CLI's own marks: a
    JSON document that merely has a "result" or "text" key is what the task asked for."""
    try:
        j = json.loads(s)
    except Exception:
        return None
    if not isinstance(j, dict):
        return None
    asked = any(a.startswith(("--output-format=json", "--json-schema"))
                or (a == "--output-format" and argv[i + 1:i + 2] == ["json"])
                for i, a in enumerate(argv))
    marked = j.get("type") == "result" or any(k in j for k in ENVELOPE_MARKS)
    return j if marked or (asked and any(k in j for k in REPLY_FIELDS)) else None


def unwrap_cli_output(s, argv=()):
    """The reply an arm wrote. From a CLI --output-format json envelope: its text field
    (claude=result, grok=text, schema=structuredOutput), exactly as it stands. Otherwise the
    string itself, less the one line end that printing it added."""
    s = s or ""
    env = cli_envelope(s, argv)
    if env is not None:
        there = [env[k] for k in REPLY_FIELDS if env.get(k) is not None]
        if there:
            v = next((x for x in there if x != ""), "")
            return v if isinstance(v, str) else json.dumps(v)
    return s[:-2] if s.endswith("\r\n") else s[:-1] if s.endswith("\n") else s


def parse_promptfoo_output(obj, argvs=None):
    """Tolerant parse of `promptfoo eval -o out.json` (rows nest at results.results[] in 0.121).
    Pull provider label, prompt_id (echoed in vars), and response output. A row whose call failed
    (response error, success false, no output, an envelope that reports a failure) carries
    "error", so it is excluded, never graded as quality 0. `argvs` is {arm name: argv}."""
    res = obj.get("results", obj)
    rows = res.get("results", res) if isinstance(res, dict) else res
    out = []
    for r in rows:
        prov = r.get("provider", {})
        label = (prov.get("label") or prov.get("id")) if isinstance(prov, dict) else str(prov)
        vars_ = r.get("vars", {}) or {}
        meta = (r.get("testCase", {}) or {}).get("metadata", {}) or r.get("metadata", {}) or {}
        pid = vars_.get("prompt_id", meta.get("prompt_id"))
        resp = r.get("response", {})
        raw = resp.get("output") if isinstance(resp, dict) else resp
        argv = (argvs or {}).get(label, ())
        if raw is not None and not isinstance(raw, str):  # promptfoo parsed a JSON reply itself
            raw = json.dumps(raw, ensure_ascii=False)
        row = {"prompt_id": pid, "arm": label, "output": unwrap_cli_output(raw, argv)}
        err = resp.get("error") if isinstance(resp, dict) else None
        err = err or envelope_error(cli_envelope(raw or "", argv) or {})
        if not err and r.get("success") is False:  # no asserts are configured: false = failed call
            err = r.get("error") or "success false"
        if err or raw is None:
            row["error"] = str(err or "no output")[-200:]
        out.append(row)
    return out


def _write_arm_wrapper(workdir, arm):
    """A shim promptfoo's exec provider calls with (prompt, contextJSON) — forward ONLY the prompt
    ($1) to the arm command, so a bare `grok/claude -p` doesn't choke on promptfoo's context arg."""
    path = os.path.join(workdir, f"arm_{arm['name']}.sh")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('#!/bin/bash\nexec ' + shlex.join(arm["cmd"]) + ' "$1"\n')
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC | stat.S_IRWXU)
    return path


class PromptfooSubstrate:
    name = "promptfoo"
    # Pinned: parse_promptfoo_output is validated against the 0.121 result shape; a benchmark
    # harness must not track a moving head (reproducibility + supply chain — ADR 0058). Bump
    # deliberately: re-validate the parser, then move this constant.
    PIN = "promptfoo@0.121.18"

    def __init__(self, bin=None):
        # explicit arg > $SKILL_BENCH_PROMPTFOO_BIN > `npx promptfoo@<pin>` (fetched on demand)
        bin = bin or os.environ.get("SKILL_BENCH_PROMPTFOO_BIN")
        self.bin = bin
        self.argv = [bin] if bin else ["npx", "--yes", self.PIN]

    def run(self, prompts, arms, workdir=None):
        workdir = workdir or tempfile.mkdtemp(prefix="skillmeasure-pf-")
        providers = [{"name": a["name"], "exec": "bash " + _write_arm_wrapper(workdir, a)} for a in arms]
        cfg = os.path.join(workdir, "promptfooconfig.json")
        out = os.path.join(workdir, "results.json")
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump(build_promptfoo_config(prompts, providers), f, indent=1)

        def all_failed(why):
            # The calls may be paid for, and so are the earlier repetitions: record, carry on.
            return [{"prompt_id": i, "arm": a["name"], "output": "", "error": why[:200]}
                    for i in range(len(prompts)) for a in arms]
        try:
            r = subprocess.run(self.argv + ["eval", "-c", cfg, "-o", out, "--no-cache"],
                               capture_output=True, timeout=1800, cwd=workdir, env=arm_env())
        except subprocess.TimeoutExpired:
            return all_failed("promptfoo timeout after 1800s")
        except OSError as e:  # nothing ran, so nothing was spent: stop
            raise RuntimeError(f"promptfoo did not launch ({e}): install node (npx), or set "
                               f"$SKILL_BENCH_PROMPTFOO_BIN, or use --substrate native")
        try:
            with open(out, encoding="utf-8") as f:
                return parse_promptfoo_output(json.load(f), {a["name"]: a["cmd"] for a in arms})
        except FileNotFoundError:
            return all_failed("promptfoo produced no output: "
                              + r.stderr.decode("utf-8", errors="replace").strip()[-160:])
        except (OSError, ValueError, RecursionError) as e:
            return all_failed(f"promptfoo's result file cannot be read: {e}")


def _newlines(s):
    """For a quoted message only: "\\r\\n" and a lone "\\r" both become "\\n"."""
    return s.replace("\r\n", "\n").replace("\r", "\n")


class NativeSubstrate:
    """Fallback: shell each (prompt, arm) directly. Hermetic — the arm cmd denies tools itself."""
    name = "native"

    def __init__(self, workers=6, timeout=300):
        self.workers = workers
        self.timeout = timeout

    def _one(self, pid, prompt, arm, cwd, env):
        # prompt passed as final argv element (universal for grok -p / claude -p), unless the arm
        # opts into stdin. Keeps long prompts off the shell (argv, not a shell string). cwd is a
        # neutral dir outside the caller's project, which blocks PROJECT-scope loading only (its
        # CLAUDE.md, .claude/skills); user-scope plugins and skills still load unless the arm
        # commands disable them. An arm's paths must be absolute (bench_skill refuses relative
        # ones). env drops the parent session (arm_env).
        # The pipes carry bytes, and those bytes are UTF-8 on every platform, because the CLIs an
        # arm drives write UTF-8. Text mode got this wrong three ways: under Windows' default
        # (cp1252) a reply holding a curly quote came back as '' with no error; with
        # errors="replace" a reply that was not UTF-8 came back with U+FFFD in it and was
        # graded; and a stdin prompt had each "\n" rewritten to "\r\n" on Windows. So: the
        # prompt's UTF-8 bytes go in unchanged, and a reply that is not UTF-8 is a failed call.
        row = {"prompt_id": pid, "arm": arm["name"]}
        try:
            data = prompt.encode("utf-8")
        except UnicodeEncodeError as e:  # a lone surrogate: no UTF-8 form, on stdin or in argv
            return {**row, "output": "", "error":
                    f"prompt cannot be sent as UTF-8 ({e.reason}, character {e.start}): arm not "
                    "run, it would have answered a different prompt. Fix that character in the "
                    "prompt set and rerun."}  # the caller keeps 200 characters: stay inside
        argv, stdin = (arm["cmd"], data) if arm.get("stdin") else (arm["cmd"] + [prompt], None)
        try:
            r = proc.run(argv, input=stdin, timeout=self.timeout, cwd=cwd, env=env)
        except subprocess.TimeoutExpired:
            return {**row, "output": "", "error": f"timeout after {self.timeout}s"}
        # unlaunchable argv (e.g. a relative path from the neutral cwd); ValueError: a NUL in it
        except (OSError, ValueError) as e:
            return {**row, "output": "", "error": f"launch failed: {e}"[:200]}
        try:
            stdout = r.stdout.decode("utf-8")
        except UnicodeDecodeError as e:
            return {**row, "output": "", "error":
                    f"reply is not UTF-8 (byte 0x{r.stdout[e.start]:02x} at offset {e.start}): "
                    "its text cannot be read back as written, so it is not graded. The arm must "
                    "write UTF-8; a Python arm on Windows needs PYTHONUTF8=1."}
        stderr = _newlines(r.stderr.decode("utf-8", errors="replace"))  # only quoted below
        row["output"] = unwrap_cli_output(stdout, arm["cmd"])
        failed = envelope_error(cli_envelope(stdout, arm["cmd"]) or {})
        if r.returncode != 0 or failed:
            # a failed or usage-limited call is not a quality result: the caller excludes it
            row["error"] = f"exit {r.returncode}{', ' + failed if failed else ''}: " \
                           f"{(stderr.strip() or row['output'])[-200:]}"
        return row

    def _in_own_dir(self, pid, prompt, arm, env):
        """One call in an empty working directory of its own: in a shared one an arm that writes a
        file handed it to every other arm and task."""
        try:
            cwd = neutral_cwd("native-substrate")
        except OSError as e:
            return {"prompt_id": pid, "arm": arm["name"], "output": "",
                    "error": f"no working directory: {e}"[:200]}
        try:
            return self._one(pid, prompt, arm, cwd, env)
        finally:
            shutil.rmtree(cwd, ignore_errors=True)

    def run(self, prompts, arms, workdir=None):
        jobs = [(i, p, a) for i, p in enumerate(prompts) for a in arms]
        env = arm_env()
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futs = [ex.submit(self._in_own_dir, i, p, a, env) for i, p, a in jobs]
            return [f.result() for f in as_completed(futs)]


def make_substrate(name, **kw):
    return {"promptfoo": PromptfooSubstrate, "native": NativeSubstrate}[name](**kw)
