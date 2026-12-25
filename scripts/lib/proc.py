#!/usr/bin/env python3
"""subprocess.run whose timeout also holds on Windows. Stdlib only.

On Windows subprocess.run kills only the program it started, then waits for the output pipes to
close. A child of that program (what a shell, a .cmd or a test runner starts) keeps them open, so
the timeout was raised only when the child ended: a check with a 1.5 s limit took 12 s (measured
2026-12-25). Here the whole process tree is ended and the wait after that is bounded. On Linux and
macOS subprocess.run does not wait for the pipes, and this is subprocess.run unchanged.
"""
import os
import subprocess

AFTER_KILL_S = 5  # how long to wait for the pipes once the tree is ended


def run(argv, input=None, timeout=None, **kw):
    """subprocess.run(argv, input=..., capture_output=True, timeout=...), bytes in and out."""
    if os.name != "nt":
        return subprocess.run(argv, input=input, capture_output=True, timeout=timeout, **kw)
    p = subprocess.Popen(argv, stdin=None if input is None else subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    try:
        out, err = p.communicate(input, timeout=timeout)
    except BaseException:  # a timeout, or Ctrl+C: nothing started here may keep running
        _end_tree(p)
        raise
    return subprocess.CompletedProcess(argv, p.returncode, out, err)


def _end_tree(p):
    """End `p` and every program it started (Windows)."""
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=AFTER_KILL_S)
    except (OSError, subprocess.TimeoutExpired):
        pass
    p.kill()  # no error when it is gone already
    try:
        p.communicate(timeout=AFTER_KILL_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        pass
