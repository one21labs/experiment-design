#!/usr/bin/env python3
"""Usage-limit guard: pause every paid `claude -p` call at 80% of a subscription window, resume
after the window resets (owner policy 2026-10-12; ADR 0099).

Why: benchmark calls draw on the SAME subscription limits as the operator's own session. Run to
exhaustion, the limit rejects calls with exit 1 and an empty stderr — a mass of ERROR cells that
reads like a harness defect (measured 2026-10-12: 46/80 and then 23/80 prescreen cells), and it
starves the operator's session too. Pausing at a threshold keeps headroom for the operator and
turns a hard failure into a wait.

Signal: `claude -p --output-format stream-json --verbose` emits a `rate_limit_event` whose
`rate_limit_info.unifiedWindows` carries `utilization` (0..1) and `resetsAt` (epoch s) per window
(five_hour, seven_day). decide() is PURE (now injected) so the policy is unit-testable; UsageGate
is the thin thread-safe wrapper every caller in the process shares (GATE).

Threshold: $SKILL_BENCH_PAUSE_AT (default 0.80); 1 disables the early pause but a REJECTED status
still waits for the reset — retrying into a closed window only manufactures ERROR cells.
"""
import json
import os
import subprocess
import sys
import threading
import time

DEFAULT_PAUSE_AT = 0.80
RESUME_BUFFER_S = 60  # a window reported reset at T is not reliably open at exactly T


def pause_at():
    try:
        return float(os.environ.get("SKILL_BENCH_PAUSE_AT", DEFAULT_PAUSE_AT))
    except ValueError:
        return DEFAULT_PAUSE_AT


def _num(v):
    """A rate-limit figure, or 0 when the event holds something else there."""
    return v if isinstance(v, (int, float)) else 0


def decide(info, threshold, now):
    """-> {"pause": bool, "resume_at": epoch|None, "why": str}. Pause when the limit already
    rejected (status other than allowed) or any window's utilization >= threshold; resume after
    the LATEST reset among the windows that triggered (all must reopen)."""
    if not info:
        return {"pause": False, "resume_at": None, "why": "no rate-limit signal"}
    windows = info.get("unifiedWindows")
    hot = {name: w for name, w in (windows if isinstance(windows, dict) else {}).items()
           if isinstance(w, dict)
           and _num(w.get("utilization")) >= threshold and _num(w.get("resetsAt")) > now}
    rejected = info.get("status") not in (None, "allowed", "allowed_warning")
    if rejected and not hot and _num(info.get("resetsAt")) > now:
        hot = {info.get("rateLimitType") or "limit": {"utilization": 1.0,
                                                      "resetsAt": info["resetsAt"]}}
    if not hot:
        return {"pause": False, "resume_at": None, "why": "below threshold"}
    resume = max(w["resetsAt"] for w in hot.values()) + RESUME_BUFFER_S
    why = ", ".join(f"{n} at {w.get('utilization', 0):.0%}" for n, w in sorted(hot.items()))
    return {"pause": True, "resume_at": resume,
            "why": ("REJECTED: " if rejected else f">= {threshold:.0%}: ") + why}


def text_of(out, errors="replace"):
    """What a program printed, as text: UTF-8 on every system. A str passes through."""
    return out.decode("utf-8", errors) if isinstance(out, bytes) else (out or "")


def envelope_error(env):
    """Pure: why a CLI's JSON result envelope is a failed call and not a reply; None when it is a
    reply. The CLI can report a failure at exit 0 (a spent balance, a turn limit), and the text it
    then puts in `result` is its own, not the model's. Only an envelope marked type=result must
    hold a `result` string: other CLIs name the field otherwise."""
    if env.get("is_error") is True:
        return f"is_error ({env.get('subtype') or 'no subtype'})"
    if env.get("type") != "result":
        return None
    if env.get("subtype") not in (None, "success"):
        return f"the result is an error: {env['subtype']}"
    if not isinstance(env.get("result"), str) and env.get("structured_output") is None:
        return "the result holds no reply text"
    return None


def parse_stream(stdout):
    """stream-json stdout -> (envelope, rate_limit_info). Also accepts a plain single-object
    --output-format json body, so older callers and test fakes keep working."""
    envelope, info = None, None
    # Events end at a line feed only: splitlines() also cuts at U+2028, U+2029 and U+0085, which
    # JSON allows unescaped inside a string, and a reply holding one was lost.
    for line in (stdout or "").split("\n"):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except (ValueError, RecursionError):  # ValueError: also an integer over Python's limit
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "rate_limit_event":
            info = ev.get("rate_limit_info") or info
        elif ev.get("type") == "result" or ("result" in ev and "type" not in ev):
            envelope = ev
    return envelope, info


def streaming(cmd):
    """Rewrite a `claude -p ... --output-format json ...` argv to stream-json (+ --verbose, which
    stream-json requires in print mode) so the rate-limit event is visible."""
    out = list(cmd)
    if "--output-format" in out:
        i = out.index("--output-format")
        out[i + 1] = "stream-json"
    else:
        i = 2
        out[i:i] = ["--output-format", "stream-json"]
    if "--verbose" not in out:
        out.insert(i + 2, "--verbose")  # beside the format flag: trailing args stay trailing
    return out


class UsageGate:
    """Process-wide: every worker thread waits while any observed window is over threshold."""

    def __init__(self, threshold=None, sleep=time.sleep, now=time.time, log=None):
        self.threshold = pause_at() if threshold is None else threshold
        self.sleep, self.now = sleep, now
        self.log = log or (lambda m: print(m, file=sys.stderr, flush=True))
        self.lock = threading.Lock()
        self.resume_at = None
        self.last = None

    def observe(self, info):
        if not info:
            return None
        d = decide(info, self.threshold, self.now())
        with self.lock:
            self.last = info
            if d["pause"] and (self.resume_at is None or d["resume_at"] > self.resume_at):
                self.resume_at = d["resume_at"]
                self.log(f"usage guard: PAUSING new calls ({d['why']}) until "
                         f"{time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(self.resume_at))}")
        return d

    def wait(self):
        """Block until no pause is in force. Returns seconds waited."""
        waited = 0.0
        while True:
            with self.lock:
                remaining = (self.resume_at or 0) - self.now()
                if remaining <= 0:
                    if self.resume_at is not None:
                        self.log("usage guard: window reset, RESUMING")
                    self.resume_at = None
                    return waited
            step = min(remaining, 300)
            self.sleep(step)
            waited += step


GATE = UsageGate()
MAX_LIMIT_WAITS = 3


def guarded_run(cmd, timeout, error, gate=None, run=None, **kw):
    """Run a `claude -p ... --output-format json` argv under the gate -> the result envelope.
    Raises `error` on timeout or failure, with the same messages the callers always raised; a
    call the limit REJECTED waits for the reset and is re-issued (up to MAX_LIMIT_WAITS).
    `input` goes in as UTF-8 bytes with its own line ends, and the output is read as UTF-8, on
    every system and for every caller (text mode is cp1252 on Windows and rewrites "\n")."""
    gate = gate or GATE
    for k in ("text", "encoding", "errors"):
        kw.pop(k, None)
    if isinstance(kw.get("input"), str):
        try:
            kw["input"] = kw["input"].encode("utf-8")
        except UnicodeEncodeError as e:
            raise error(f"prompt cannot be sent as UTF-8 ({e.reason}, character {e.start}): claude "
                        f"not run")
    for _ in range(MAX_LIMIT_WAITS + 1):
        gate.wait()
        try:
            r = (run or subprocess.run)(streaming(cmd), capture_output=True, timeout=timeout,
                                        **kw)
        except subprocess.TimeoutExpired:
            raise error(f"claude timeout after {timeout}s")
        stdout, stderr = text_of(r.stdout), text_of(r.stderr)
        envelope, info = parse_stream(stdout)
        d = gate.observe(info)
        if r.returncode == 0 and envelope is not None:
            failed = envelope_error(envelope)
            if not failed:
                return envelope
            if not (d and d["pause"] and "REJECTED" in d["why"]):
                raise error(f"claude exit 0, but {failed}: {str(envelope.get('result'))[-200:]}")
        if not (d and d["pause"] and "REJECTED" in d["why"]):
            break
    if r.returncode != 0:
        raise error(f"claude exit {r.returncode}: {stderr[-300:]}")
    raise error(f"claude returned no result event: {stdout[-300:]!r}")
