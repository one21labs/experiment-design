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
# Prints "boom" and two bytes no platform's default decoding reads (0xff is not UTF-8, 0x9d is
# not cp1252) on stderr, then exits with the code in its first argument.
NOISY_EXIT = "import sys; sys.stderr.buffer.write(b'boom \\xff\\x9d'); sys.exit(int(sys.argv[1]))"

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
        orig = sc.subprocess.run

        def spy(argv, **kw):
            seen.append(kw["cwd"])
            return orig(argv, **kw)
        sc.subprocess.run = spy
        try:
            self.assertTrue(sc.run_check(py(ONLY_OUTPUT_TXT), "x"))
        finally:
            sc.subprocess.run = orig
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

    def test_check_of_and_text_of_read_both_expectation_shapes(self):
        self.assertIsNone(sc.check_of("plain"))
        self.assertIsNone(sc.check_of({"text": "judged"}))
        self.assertEqual(sc.check_of({"text": "t", "check": ["c"]}), ["c"])
        self.assertEqual(sc.text_of("plain"), "plain")
        self.assertEqual(sc.text_of({"text": "t", "check": ["c"]}), "t")


if __name__ == "__main__":
    unittest.main()
