#!/usr/bin/env python3
"""Tests for script_check.py: real checks, each a small program run by this Python
(sys.executable -c ...) so the same checks run on Linux and on Windows; no CLI or network."""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(__file__))
import script_check as sc  # noqa: E402


def py(script, *args):
    """A check that runs on every system: this Python running `script`, as an argv."""
    return [sys.executable, "-c", script] + list(args)


# Exit 0 when the reply on stdin holds "answer", else exit 1.
HAS_ANSWER = "import sys; sys.exit(0 if 'answer' in sys.stdin.read() else 1)"
# Exit 0 when stdin and the file at $BENCH_OUTPUT_FILE hold the same bytes, else exit 1.
STDIN_IS_FILE = ("import os, sys\n"
                 "with open(os.environ['BENCH_OUTPUT_FILE'], 'rb') as f:\n"
                 "    sys.exit(0 if sys.stdin.buffer.read() == f.read() else 1)\n")
# Exit 0 when the working directory holds output.txt and nothing else, else exit 1.
ONLY_OUTPUT_TXT = "import os, sys; sys.exit(0 if os.listdir('.') == ['output.txt'] else 1)"
BOOM_EXIT_2 = "import sys; sys.stderr.write('boom\\n'); sys.exit(2)"
SLEEP_5 = "import time; time.sleep(5)"
# Writes the bytes it got on stdin and in the file, as hex, to the path in its first argument.
REPORT_BYTES = ("import json, os, sys\n"
                "with open(os.environ['BENCH_OUTPUT_FILE'], 'rb') as f:\n"
                "    seen = [sys.stdin.buffer.read().hex(), f.read().hex()]\n"
                "with open(sys.argv[1], 'w') as f:\n"
                "    json.dump(seen, f)\n")
# Prints "boom" and two bytes that are not UTF-8, the encoding run_check reads a check's output
# in (0xff never occurs in UTF-8; 0x9d is a continuation byte with no lead byte before it), on
# stderr, then exits with the code in its first argument.
NOISY_EXIT = "import sys; sys.stderr.buffer.write(b'boom \\xff\\x9d'); sys.exit(int(sys.argv[1]))"
# The way most checks are written: the reply read in text mode, with no encoding named. Each
# exits 0 when the reply holds its needle (written as an escape, so the argv stays ASCII).
TEXT_FILE_HAS_QUOTE = ("import os, sys\n"
                       "with open(os.environ['BENCH_OUTPUT_FILE']) as f:\n"
                       "    sys.exit(0 if '\\u201d' in f.read() else 1)\n")
TEXT_STDIN_HAS_CAFE = "import sys; sys.exit(0 if 'caf\\u00e9' in sys.stdin.read() else 1)"
# Prints "café → bad" as UTF-8 on stderr, then exits 2.
UTF8_STDERR_EXIT_2 = ("import sys; sys.stderr.buffer.write("
                      "'caf\\u00e9 \\u2192 bad'.encode('utf-8')); sys.exit(2)")
# Prints "out" on stdout and "boom" on stderr, then exits 2.
OUT_AND_BOOM_EXIT_2 = ("import sys; sys.stdout.write('out\\n'); sys.stderr.write('boom\\n'); "
                       "sys.exit(2)")
# Prints two lines with a Windows line end between them on stderr, then exits 2.
CRLF_STDERR_EXIT_2 = "import sys; sys.stderr.buffer.write(b'one\\r\\ntwo'); sys.exit(2)"

FIX = ("The check must get the reply's exact text as UTF-8 with its newlines unchanged, on every "
       "system. Fix script_check.run_check: write output.txt and stdin as output.encode('utf-8') "
       "in binary mode (text mode uses the platform's encoding, cp1252 on Windows, and turns "
       "\\n into \\r\\n there).")


def seen_by_check(reply):
    """What a check gets for `reply`: (the bytes on stdin, the bytes in $BENCH_OUTPUT_FILE)."""
    fd, report = tempfile.mkstemp(prefix="bench-check-test-")
    os.close(fd)
    try:
        sc.run_check(py(REPORT_BYTES, report), reply)
        with open(report) as f:
            on_stdin, in_file = json.load(f)
    finally:
        os.remove(report)
    return bytes.fromhex(on_stdin), bytes.fromhex(in_file)


class caller_utf8_mode(object):
    """For the block, the caller's own PYTHONUTF8 is `value` (None = not set); restored after."""

    def __init__(self, value):
        self.value = value

    def __enter__(self):
        self.was = os.environ.pop("PYTHONUTF8", None)
        if self.value is not None:
            os.environ["PYTHONUTF8"] = self.value

    def __exit__(self, *exc):
        os.environ.pop("PYTHONUTF8", None)
        if self.was is not None:
            os.environ["PYTHONUTF8"] = self.was


class TestScriptCheck(unittest.TestCase):
    def test_exit_0_is_met_and_exit_1_is_not(self):
        self.assertIs(sc.run_check(py(HAS_ANSWER), "the answer is 42"), True)
        self.assertIs(sc.run_check(py(HAS_ANSWER), "no idea"), False)

    def test_reply_arrives_on_stdin_and_at_the_output_file(self):
        self.assertTrue(sc.run_check(py(STDIN_IS_FILE), "x\ny"))

    def test_check_gets_the_reply_as_utf8_with_newlines_unchanged(self):
        # A reply is model text: arrows, accents, emoji and its own line ends. A check that
        # greps or parses it must see the same bytes on Linux and on Windows.
        for reply in ("one\ntwo\n", "a\r\nb", "na\u00efve caf\u00e9",
                      "the answer is \u2192 42 \u2713", "\U0001f600"):
            want = reply.encode("utf-8")
            try:
                on_stdin, in_file = seen_by_check(reply)
            except UnicodeError as e:
                self.fail("run_check raised %r for the reply %a before the check could judge it. "
                          "%s" % (e, reply, FIX))
            for where, got in (("on stdin", on_stdin), ("in $BENCH_OUTPUT_FILE", in_file)):
                with self.subTest(reply=ascii(reply), where=where):
                    self.assertEqual(got, want, "the check got other bytes %s than the reply "
                                     "%a encoded as UTF-8. %s" % (where, reply, FIX))

    def test_runs_in_a_fresh_dir_that_is_removed_after(self):
        seen = []
        orig = sc.proc.run

        def spy(argv, **kw):
            seen.append(kw["cwd"])
            return orig(argv, **kw)
        sc.proc.run = spy
        try:
            self.assertTrue(sc.run_check(py(ONLY_OUTPUT_TXT), "x"))
        finally:
            sc.proc.run = orig
        self.assertFalse(os.path.exists(seen[0]))

    def test_any_other_outcome_is_an_error_never_not_met(self):
        # A broken check is not evidence the arm missed the expectation.
        for argv, kw in ((py(BOOM_EXIT_2), {}), (py(SLEEP_5), {"timeout": 0.2}),
                         (["/nonexistent/check"], {})):
            with self.assertRaises(sc.CheckError, msg=argv):
                sc.run_check(argv, "x", **kw)
        with self.assertRaises(sc.CheckError) as ctx:
            sc.run_check(py(BOOM_EXIT_2), "x")
        self.assertIn("boom", str(ctx.exception))

    def test_output_the_check_prints_that_is_not_text_leaves_the_outcome_alone(self):
        # What a check prints is only ever quoted in a CheckError. Bytes that will not decode
        # must not turn a verdict into a crash, nor empty the message of a failed check.
        fix = ("Fix script_check.run_check: capture the check's output as bytes and decode it "
               "with errors='replace', only where the CheckError message quotes it.")
        self.assertIs(sc.run_check(py(NOISY_EXIT, "0"), "x"), True, fix)
        self.assertIs(sc.run_check(py(NOISY_EXIT, "1"), "x"), False, fix)
        with self.assertRaises(sc.CheckError) as ctx:
            sc.run_check(py(NOISY_EXIT, "2"), "x")
        self.assertIn("boom", str(ctx.exception), "the CheckError lost what the check printed "
                      "because part of it was not decodable. " + fix)
        self.assertIn("boom \ufffd\ufffd", str(ctx.exception), "the two bytes that are not "
                      "UTF-8 must each show as U+FFFD: the check's output is read as UTF-8 on "
                      "every system, not in the platform's encoding (cp1252 reads 0xff as a "
                      "letter). Fix script_check.run_check: decode it with encoding='utf-8', "
                      "errors='replace'.")

    def test_text_mode_python_check_reads_a_non_ascii_reply(self):
        # Most checks read the reply in text mode with no encoding named. On Windows that is
        # cp1252 unless Python's UTF-8 mode is on: the reply's UTF-8 bytes then decode wrong (a
        # needle is missed) or not at all (byte 0x9d of a curly quote: the check dies with a
        # traceback, Python exits 1, and the cell is scored "not met" for a reply that met it).
        fix = ("Fix script_check.run_check: env.setdefault('PYTHONUTF8', '1') in the check's "
               "environment, on every system, so a Python check reads the reply as the UTF-8 "
               "it is written in.")
        with caller_utf8_mode(None):
            self.assertIs(sc.run_check(py(TEXT_FILE_HAS_QUOTE), "she said \u201chi\u201d"), True,
                          "a check that reads $BENCH_OUTPUT_FILE in text mode did not find the "
                          "right curly quote (U+201D) the reply holds. " + fix)
            self.assertIs(sc.run_check(py(TEXT_STDIN_HAS_CAFE), "un caf\u00e9 noir"), True,
                          "a check that reads stdin in text mode did not find 'caf\u00e9' in "
                          "the reply. " + fix)

    def test_utf8_mode_the_caller_set_is_kept(self):
        seen = []
        orig = sc.proc.run

        def spy(argv, **kw):
            seen.append(kw["env"].get("PYTHONUTF8"))
            return orig(argv, **kw)
        sc.proc.run = spy
        try:
            with caller_utf8_mode("0"):
                sc.run_check(py(HAS_ANSWER), "answer")
            with caller_utf8_mode(None):
                sc.run_check(py(HAS_ANSWER), "answer")
        finally:
            sc.proc.run = orig
        self.assertEqual(seen, ["0", "1"], "the check's PYTHONUTF8 must be the caller's own "
                         "value when they set one, and '1' when they did not. Fix "
                         "script_check.run_check: env.setdefault('PYTHONUTF8', '1'), not an "
                         "assignment and not a platform branch.")

    def test_reply_that_is_not_encodable_is_a_check_error_not_a_crash(self):
        # A lone surrogate (half an emoji, possible from a JSON envelope) has no UTF-8 form.
        # That must exclude one cell, not abort the run with a UnicodeEncodeError.
        try:
            with self.assertRaises(sc.CheckError) as ctx:
                sc.run_check(py(HAS_ANSWER), "x \ud83d")
        except UnicodeError as e:
            self.fail("run_check raised %r, not a CheckError, for a reply holding a lone "
                      "surrogate: that aborts the whole run instead of excluding one cell. Fix "
                      "script_check.run_check: catch UnicodeEncodeError around "
                      "output.encode('utf-8') and raise CheckError saying what happened, why "
                      "and what to do." % (e,))
        said = str(ctx.exception)
        for part in ("U+D83D", "surrogate", "UTF-8", "excluded"):
            self.assertIn(part, said, "the CheckError for an unencodable reply must say what "
                          "happened, why and what to do next; it lacks %r." % part)

    def test_output_the_check_prints_is_quoted_as_utf8_with_plain_newlines(self):
        fix = ("Fix script_check.run_check: decode what the check printed with "
               "encoding='utf-8', errors='replace' and universal newlines, not the platform's "
               "encoding (cp1252 on Windows shows UTF-8 as mojibake).")
        with self.assertRaises(sc.CheckError) as ctx:
            sc.run_check(py(UTF8_STDERR_EXIT_2), "x")
        self.assertIn("caf\u00e9 \u2192 bad", str(ctx.exception), "the CheckError does not "
                      "quote the check's UTF-8 stderr as it was written. " + fix)
        with self.assertRaises(sc.CheckError) as ctx:
            sc.run_check(py(CRLF_STDERR_EXIT_2), "x")
        self.assertIn("one\ntwo", str(ctx.exception), "a Windows line end in the check's "
                      "output must be quoted as '\\n'. " + fix)

    def test_stderr_is_quoted_in_preference_to_stdout(self):
        with self.assertRaises(sc.CheckError) as ctx:
            sc.run_check(py(OUT_AND_BOOM_EXIT_2), "x")
        fix = ("A failed check explains itself on stderr; stdout is quoted only when stderr is "
               "empty. Fix script_check.run_check: quote `r.stderr or r.stdout`, in that order.")
        # The quoted part only: the path of this Python, also in the message, may hold "out".
        quoted = str(ctx.exception).split("(0 = met, 1 = not met): ", 1)[-1]
        self.assertIn("boom", quoted, "the CheckError lacks the check's stderr. " + fix)
        self.assertNotIn("out", quoted, "the CheckError quotes the check's stdout "
                         "although it wrote to stderr. " + fix)

    def test_check_of_and_text_of_read_both_expectation_shapes(self):
        self.assertIsNone(sc.check_of("plain"))
        self.assertIsNone(sc.check_of({"text": "judged"}))
        self.assertEqual(sc.check_of({"text": "t", "check": ["c"]}), ["c"])
        self.assertEqual(sc.text_of("plain"), "plain")
        self.assertEqual(sc.text_of({"text": "t", "check": ["c"]}), "t")


class TestCheckFailures(unittest.TestCase):
    """Outside review, December 2026."""

    def test_a_file_or_argument_problem_is_a_check_error_not_a_crash(self):
        from unittest import mock
        with mock.patch.object(sc.tempfile, "mkdtemp", side_effect=OSError(28, "disk full")):
            with self.assertRaises(sc.CheckError):
                sc.run_check(py(HAS_ANSWER), "x")
        with mock.patch.object(sc, "open", side_effect=OSError(28, "disk full"), create=True):
            with self.assertRaises(sc.CheckError):
                sc.run_check(py(HAS_ANSWER), "x")
        with self.assertRaises(sc.CheckError):
            sc.run_check(py("pass\0"), "x")

    def test_a_check_that_died_with_exit_1_is_scored_by_the_contract_and_reported(self):
        # Python exits 1 on any uncaught exception. json.load on a reply that is not JSON is
        # often the check itself, so the score stands; the report must show it to the reader.
        crashes = []
        self.assertIs(sc.run_check(py("raise RuntimeError('broken checker')"), "x",
                                   crashes=crashes), False)
        self.assertEqual(len(crashes), 1)
        self.assertIn("RuntimeError: broken checker", crashes[0])
        for quiet in ("import sys; sys.exit(1)", "assert False, 'not met'"):
            crashes = []
            self.assertIs(sc.run_check(py(quiet), "x", crashes=crashes), False)
            self.assertEqual(crashes, [])

    def test_a_timeout_is_kept_when_the_check_left_a_child_running(self):
        # Windows: killing the check left its child holding the pipes, and the timeout was
        # raised only when that child ended.
        import time
        start = time.monotonic()
        with self.assertRaises(sc.CheckError):
            sc.run_check(py("import subprocess, sys; "
                            "subprocess.run([sys.executable, '-c', 'import time; time.sleep(12)'])"),
                         "x", timeout=1.5)
        self.assertLess(time.monotonic() - start, 9)


if __name__ == "__main__":
    unittest.main()
