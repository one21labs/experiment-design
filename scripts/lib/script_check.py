#!/usr/bin/env python3
"""Script-graded expectations for bench_skill.py: an executable check in place of the judge.

An expectation written as {"text": ..., "check": [argv...]} is met when its check exits 0 and not
met when it exits 1. The check reads the arm's reply on stdin and finds it again at
$BENCH_OUTPUT_FILE (for tools that want a path), both as UTF-8 with the reply's own line ends,
the same bytes on Linux and on Windows; a Python check gets PYTHONUTF8=1 (unless the caller set
it), so reading the reply in text mode works too. It runs in a fresh empty temp dir with a timeout
and the parent session detached, and the dir is deleted after. Nothing more is isolated: a check
that runs model-written code owns any deeper sandbox (wrap it in docker, say). Any other exit, a
timeout, or a check that will not launch is a CheckError: the cell is recorded and excluded, never
scored as not met, the same rule the judge's failures follow. One case that rule cannot see: a Python
check that dies on an exception also exits 1. It is scored not met (json.load on a reply that is not
JSON is often the whole check) and named in the report, so a broken check shows. An executable check has no family
bias at all (skills/skill-test/references/empirical-evals.md, "Mechanize first").
"""
import io, os, re, shutil, subprocess, tempfile
import proc
from hermetic_driver import detached_env


class CheckError(RuntimeError):
    pass


def check_of(expectation):
    """Pure: the check argv of an expectation, or None when the judge grades it."""
    return expectation.get("check") if isinstance(expectation, dict) else None


def text_of(expectation):
    """Pure: the expectation's text, whether it is a bare string or a {"text": ...} object."""
    return expectation.get("text", "") if isinstance(expectation, dict) else expectation


def uncaught_exception(stderr):
    """Pure: the last line of a Python traceback that ended a check, or None. A failed `assert`
    is how a check says "not met", so AssertionError is not reported."""
    lines = [x for x in stderr.strip().splitlines() if x.strip()]
    if (lines and re.match(r"[\w.]+(:|$)", lines[-1]) and not lines[-1].startswith("AssertionError")
            and any(x.startswith("Traceback (most recent call last):") for x in lines)):
        return lines[-1][-200:]
    return None


def run_check(argv, output, timeout=120, crashes=None):
    """Run one check against an arm's reply -> True (exit 0) / False (exit 1); else CheckError.
    `crashes`, a list, gets a line for each exit 1 that was an uncaught Python exception."""
    try:
        d = tempfile.mkdtemp(prefix="bench-check-")
    except OSError as e:
        raise CheckError(f"check {argv[0]} not run: no temp dir ({e})")
    try:
        path = os.path.join(d, "output.txt")
        # Bytes, not text mode: text mode writes the platform's encoding (cp1252 on Windows) and
        # turns "\n" into "\r\n" there, so a check would judge a reply the arm never wrote.
        try:
            data = output.encode("utf-8")
        except UnicodeEncodeError as e:
            # Not a verdict and not a crash of the whole run: one cell that cannot be judged.
            raise CheckError(
                f"check {argv[0]} not run: the reply holds U+{ord(output[e.start]):04X} at "
                f"character {e.start}, a lone surrogate (half of a character pair, usually from "
                f"a truncated or badly decoded JSON envelope), which has no UTF-8 form, so the "
                f"check cannot be given the reply. The cell is excluded, not scored. Next: "
                f"rerun the cell, or fix where the reply is decoded so the pair stays whole.")
        try:
            with open(path, "wb") as f:
                f.write(data)
        except OSError as e:
            raise CheckError(f"check {argv[0]} not run: the reply could not be written ({e})")
        env = {**detached_env(), "BENCH_OUTPUT_FILE": path}
        # A Python check that reads the reply in text mode (open(path), sys.stdin.read()) must
        # read it as the UTF-8 it is. Without this, Windows decodes it as cp1252: a needle is
        # missed, or the check dies on a byte such as 0x9d, exits 1 and is scored "not met".
        # setdefault on every system: the caller's own choice wins.
        env.setdefault("PYTHONUTF8", "1")
        try:
            r = proc.run(argv, input=data, timeout=timeout, cwd=d, env=env)
        except subprocess.TimeoutExpired:
            raise CheckError(f"check {argv[0]} timeout after {timeout}s")
        except (OSError, ValueError) as e:  # ValueError: a NUL in an argument
            raise CheckError(f"check did not launch: {e}")
        if r.returncode in (0, 1):
            died = r.returncode and uncaught_exception(r.stderr.decode("utf-8", "replace"))
            if died and crashes is not None:
                crashes.append(f"{' '.join(argv)[:200]}: {died}")
            return r.returncode == 0
        # What the check printed is only quoted here, stderr before stdout, read as UTF-8 on
        # every system (the platform's encoding shows UTF-8 as mojibake on Windows) with any
        # line end -> "\n"; a byte that is not UTF-8 becomes U+FFFD rather than an error that
        # hides the exit code.
        said = io.TextIOWrapper(io.BytesIO(r.stderr or r.stdout), encoding="utf-8",
                                errors="replace").read()
        raise CheckError(f"check {argv[0]} exit {r.returncode} (0 = met, 1 = not met): "
                         f"{said.strip()[-200:]}")
    finally:
        shutil.rmtree(d, ignore_errors=True)
