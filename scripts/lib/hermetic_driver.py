#!/usr/bin/env python3
"""Shared hermetic `claude -p` driver for benchmark harnesses (ADR 0023, issue #110).

One home for the executor plumbing every hermetic benchmark harness needs -- import this instead
of copying it (issue #110). Stdlib only. The two pre-#110 harnesses in one21tools' benchmarks/ at commit 0a1834d
(2026-07-10-tiered-execution-fullgrid/harness.py, 2026-07-10-routing-escalation/checker_harness.py)
are append-only snapshots and keep their copies.

The hermetic pattern (ADR 0023):
  - CLAUDE_CONFIG_DIR -> $HOME/issue30/claude-config (clean config: no plugins, credentials only)
  - --disallowedTools CLAUDE_DENY_TOOLS (real tool denial, not a runner convention)
  - prompt on stdin; NEUTRAL_FRAME as the prompt-level counterpart of the deny list
  - every call run from an empty scratch cwd OUTSIDE the repo checkout (CLAUDE_CONFIG_DIR does
    not stop project-level CLAUDE.md auto-discovery by cwd traversal -- verified empirically,
    see one21tools' benchmarks/2026-07-10-tiered-execution-fullgrid/README.md)

Every call result carries start/end UTC timestamps so pre-registration-precedes-run is readable
off the records themselves, not only off git commit ordering.
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import usage_guard

DEFAULT_TIMEOUT_S = 600

# One language-neutral deny-list home (ADR 0041): newline-delimited deny_tools.txt, read here
# for python and via `mapfile -t DENY < .../deny_tools.txt` for bash harnesses. Includes the
# task/collaboration + subagent tools (issue #108) -- without them a nested `claude -p` session
# reads and writes the PARENT session's shared task list (an ADR 0023 hermeticity hole).
CLAUDE_DENY_TOOLS = Path(__file__).with_name("deny_tools.txt").read_text().split()

NEUTRAL_FRAME = (
    "Respond directly from the request text below. Do not read files, search the repository, "
    "run commands, or use any tools -- answer using only the text given in this request."
)


# Variables that make a child `claude -p` part of the PARENT Claude Code session, when the harness
# itself runs inside one. Measured 2026-10-12 in a cloud session: inherited, they gave the child the
# parent's session id (concurrent cells then hung or exited 1 with empty stderr), synced the
# account's skills, and injected the parent's attribution + user-email reminders into a "bare" arm.
# Auth variables survive (a credential is not session state), and so does the CLI's stream
# watchdog: without it a stalled response hung a cell for the full timeout (measured 2026-10-12).
PARENT_SESSION_PREFIXES = ("CLAUDE_CODE_", "CLAUDE_", "CCR_")
PARENT_SESSION_NAMES = ("CLAUDECODE", "SESSION_INGRESS_URL", "AI_AGENT")
KEEP = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_SKIP_BEDROCK_AUTH",
        "CLAUDE_CODE_SKIP_VERTEX_AUTH", "CLAUDE_CODE_SKIP_FOUNDRY_AUTH",
        "CLAUDE_ENABLE_STREAM_WATCHDOG")


def detached_env():
    """The caller's environment minus any parent Claude Code session (PARENT_SESSION_* above);
    auth/provider keys in KEEP survive. The one home of that filter."""
    return {k: v for k, v in os.environ.items()
            if k in KEEP or not (k in PARENT_SESSION_NAMES
                                      or k.startswith(PARENT_SESSION_PREFIXES))}


def build_env(effort="medium"):
    """Per-call environment, identical across arms (protocol symmetry): detached_env() plus the
    hermetic overrides below."""
    env = detached_env()
    home = os.path.expanduser("~")
    env["PATH"] = os.path.join(home, ".local", "bin") + os.pathsep + env.get("PATH", "")
    # Clean auth-only config dir. Override with $SKILL_BENCH_CONFIG_DIR when installed elsewhere;
    # the default ~/issue30/claude-config is the author's layout (a consumer creates their own).
    env["CLAUDE_CONFIG_DIR"] = os.environ.get(
        "SKILL_BENCH_CONFIG_DIR", os.path.join(home, "issue30", "claude-config"))
    env["CLAUDE_EFFORT"] = effort
    return env


def instructions_above(folder):
    """The first CLAUDE.md or CLAUDE.local.md at or above `folder`, else None: the files the CLI
    loads by walking up from its working directory."""
    d = os.path.realpath(folder)
    for up in (d, *map(str, Path(d).parents)):
        for name in ("CLAUDE.md", "CLAUDE.local.md"):
            if os.path.exists(os.path.join(up, name)):
                return os.path.join(up, name)
    return None


def neutral_cwd(outdir):
    """An empty scratch cwd OUTSIDE the repo checkout (see module docstring), named after outdir.

    Built under the system temp dir, never under outdir: every caller passes its outputs dir,
    which lives inside the checkout, so the old `<outdir>/cwd` auto-discovered this repo's
    CLAUDE.md into every arm (measured 2026-10-12: a bare call under benchmarks/ quoted its
    heading). The precondition is enforced here rather than trusted to each caller: a temp dir
    that was itself moved below a project's instructions ($TMPDIR, or TEMP on Windows) raises."""
    found = instructions_above(tempfile.gettempdir())
    if found:
        raise RuntimeError(
            f"the temp dir {tempfile.gettempdir()} is below {found}, which every arm would load, "
            f"the bare one too. Set TMPDIR (TEMP on Windows) to a folder with no CLAUDE.md "
            f"above it, and run again")
    return tempfile.mkdtemp(prefix=f"neutral-cwd-{Path(outdir).name}-")


def fresh_copy(src, tag=None):
    """A private temp copy of a scenario bundle for ONE call — per-cell fresh-copy hermetics:
    no cell ever sees another cell's writes. Caller removes it (shutil.rmtree) after capture.

    The dir name is neutral: a cell tag in it (cell-S1-C-r1-...) told a subject with a cwd
    which arm it was in. `tag` is ignored, kept only so frozen benchmark callers still run.

    A link that leads out of the copy is refused (ValueError): a cell writing through it changed
    the source, and with it what every later cell reads."""
    workdir = tempfile.mkdtemp(prefix="cell-")
    shutil.rmtree(workdir)
    shutil.copytree(src, workdir, symlinks=True)
    root = os.path.realpath(workdir)
    for folder, dirs, files in os.walk(workdir):
        for p in (os.path.join(folder, n) for n in dirs + files):
            if os.path.islink(p) and not os.path.realpath(p).startswith(root + os.sep):
                link, target = os.path.relpath(p, workdir), os.readlink(p)
                shutil.rmtree(workdir, ignore_errors=True)
                raise ValueError(
                    f"{src}: the link {link} -> {target} leads out of the bundle, so cells would "
                    f"share that file. Replace it with a copy, or with a relative link to a file "
                    f"inside the bundle")
    return workdir


def capture_artifacts(workdir, src, pattern="*.md", limit=None):
    """Every file matching pattern that the CELL created (absent from the source bundle).
    The #185 armd lesson: capture for EVERY arm, and never sweep pre-existing corpus files —
    an arm-skewed capture grades as quality when it is infrastructure (#191).

    The text is what the cell wrote: whole, with its own line ends. A file that is not UTF-8
    raises ValueError (record an ERROR cell); one longer than `limit` characters, when a caller
    sets one, ends in a line that says so."""
    out = {}
    for p in Path(workdir).rglob(pattern):
        rel = str(p.relative_to(workdir))
        if not (Path(src) / rel).exists() and p.is_file():
            try:
                text = p.read_bytes().decode("utf-8")
            except UnicodeDecodeError as e:
                raise ValueError(f"artifact {rel} is not UTF-8 (byte offset {e.start}): it cannot "
                                 f"be graded as written") from e
            if limit is not None and len(text) > limit:
                text = text[:limit] + f"\n[cut at {limit} of {len(text)} characters by the harness]"
            out[rel] = text
    return out


def safe_get(d, *keys, default=None):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


def _invoke_claude(prompt, model, env, cwd, timeout, run=subprocess.run, allow=(), extra_args=(),
                   gate=None):
    """One `claude -p` subprocess call. `run` is injectable for tests.

    `allow` is the ADR 0052 carve-out: tools REMOVED from the deny list for a skill/agent arm
    (e.g. Read/Grep/Glob/Bash for a retrospect cell). Every name must exist in the deny list —
    allowing an unknown name is a harness spec error, not a silent no-op. `extra_args` appends
    raw CLI args (e.g. --append-system-prompt, --plugin-dir) after the deny flags.
    """
    unknown = set(allow) - set(CLAUDE_DENY_TOOLS)
    if unknown:
        raise ValueError(f"allow names not in deny list: {sorted(unknown)}")
    deny = [t for t in CLAUDE_DENY_TOOLS if t not in set(allow)]
    # Resolved on the call's own PATH, as POSIX exec does: Windows searches the PARENT's PATH for a
    # bare name, so an arm could run another claude than the judge did.
    exe = shutil.which("claude", path=(env or {}).get("PATH")) or "claude"
    if exe.lower().endswith((".cmd", ".bat")) and any(c in a for a in extra_args for c in "\r\n%"):
        raise ValueError(f"{exe} is a batch file: cmd.exe would cut or change an extra argument "
                         f"that holds a line break or a %. Install the native claude.exe, or pass "
                         f"that text as a file (--append-system-prompt-file)")
    cmd = [exe, "-p", "--model", model, "--output-format", "json",
           "--disallowedTools", *deny, *extra_args]
    started = datetime.now(timezone.utc)
    start = time.monotonic()

    def result(response, envelope, error):
        return {
            "response": response, "envelope": envelope, "error": error,
            "max_output_tokens": env.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"),
            "duration_s": time.monotonic() - start,
            "timestamps": {"start": started.isoformat(),
                           "end": datetime.now(timezone.utc).isoformat()},
        }

    # Bytes both ways, as in substrate.NativeSubstrate: text mode rewrites "\n" on Windows, and a
    # byte that is not UTF-8 raised out of the run (or, on Windows, emptied the stream).
    try:
        proc = run(usage_guard.streaming(cmd), input=prompt.encode("utf-8"), capture_output=True,
                   env=env, cwd=cwd, timeout=timeout)
        stdout = usage_guard.text_of(proc.stdout, errors="strict")
    except subprocess.TimeoutExpired:
        return result("", None, f"timeout after {timeout}s")
    except UnicodeEncodeError as e:
        return result("", None, f"prompt cannot be sent as UTF-8 ({e.reason}, character "
                                f"{e.start}): claude not run")
    except UnicodeDecodeError as e:
        return result("", None, f"reply is not UTF-8 (byte offset {e.start})")
    except (OSError, ValueError) as e:  # ValueError: a NUL in an argument
        return result("", None, f"claude did not launch: {e}")
    stderr = usage_guard.text_of(proc.stderr)  # only quoted below
    envelope, info = usage_guard.parse_stream(stdout)
    verdict = (gate or usage_guard.GATE).observe(info)
    failed = usage_guard.envelope_error(envelope) if envelope is not None else None
    if envelope is not None and not failed and not isinstance(envelope.get("result"), str):
        failed = "the result holds no reply text"
    if proc.returncode != 0 or envelope is None or failed:
        out = result("", envelope if proc.returncode == 0 else None,
                     f"nonzero exit {proc.returncode}: {stderr[-2000:]}"
                     if proc.returncode != 0 else
                     f"exit 0, but {failed}: {str(envelope.get('result'))[-500:]}" if failed else
                     f"json parse failure: no result event; stdout_tail={stdout[-500:]!r}")
        out["usage_limited"] = bool(verdict and verdict["pause"] and "REJECTED" in verdict["why"])
        return out
    return result(envelope["result"], envelope, None)


def do_call(prompt, model, env, cwd, timeout=DEFAULT_TIMEOUT_S, run=subprocess.run,
            allow=(), extra_args=(), gate=None):
    """One claude -p call; retries ONCE on timeout or nonzero exit, then gives up.

    Usage-limit policy (usage_guard, ADR 0099): every attempt first waits out any pause the gate
    holds (a window at >= 80%), and an attempt the limit REJECTED waits for the reset and is
    re-issued without spending the one retry — a closed window is not a cell failure."""
    gate = gate or usage_guard.GATE

    def attempt():
        for _ in range(usage_guard.MAX_LIMIT_WAITS + 1):
            gate.wait()
            a = _invoke_claude(prompt, model, env, cwd, timeout, run=run, allow=allow,
                               extra_args=extra_args, gate=gate)
            if not a.get("usage_limited"):
                return a
        return a

    first = attempt()
    first["retried"] = False
    if first["error"] is None:
        return first
    retry = attempt()
    retry["retried"] = True
    # the failed attempt was billed too; None (no envelope) is charged an estimate downstream
    retry["first_attempt_cost_usd"] = safe_get(first["envelope"], "total_cost_usd")
    return retry


CAP_HIT_FRACTION = 0.97


def summarize_call(call, requested_model=None):
    """Per-call record for a cell file: envelope figures + wall-clock + timestamps. With an exact
    `claude-*` requested_model, a call the envelope says another model served is an ERROR cell: a
    silently substituted model would measure the wrong arm (an alias cannot be checked).

    A reply whose output tokens reach CAP_HIT_FRACTION of the call's CLAUDE_CODE_MAX_OUTPUT_TOKENS
    is an ERROR cell too: past the cap the CLI returns only the reply's LAST chunk, so a grader
    scores a fragment."""
    env = call.get("envelope")
    served = sorted(((env or {}).get("modelUsage") or {}).keys())
    error = call.get("error")
    if (not error and served and requested_model and requested_model.startswith("claude-")
            and requested_model not in served):
        error = f"requested {requested_model}, envelope served {served}"
    cap = call.get("max_output_tokens")
    out_tokens = safe_get(env, "usage", "output_tokens") or 0
    if not error and cap and out_tokens >= int(cap) * CAP_HIT_FRACTION:
        error = f"output hit the {cap}-token cap ({out_tokens}): partial capture"
    return {
        "duration_ms_wall": round(call.get("duration_s", 0.0) * 1000, 1),
        "duration_ms": safe_get(env, "duration_ms"),
        "duration_api_ms": safe_get(env, "duration_api_ms"),
        "cost_usd": safe_get(env, "total_cost_usd"),
        "usage": (env or {}).get("usage") if env else None,
        "stop_reason": safe_get(env, "stop_reason"),
        "timestamps": call.get("timestamps"),
        "error": error,
        "served_models": served,
        "retried": call.get("retried", False),
        "first_attempt_cost_usd": call.get("first_attempt_cost_usd"),
    }
