#!/usr/bin/env python3
"""What the grok callers (judge.py, crossfamily_judge.py) let the grok CLI see. The CLI is replaced
by a record of how it was started; grok_offer.py checks the real one against a made-up server."""
import getpass, hashlib, json, os, re, shutil, sys, tempfile, unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crossfamily_judge  # noqa: E402
import judge  # noqa: E402

HOMES = ("GROK_HOME", "HOME", "USERPROFILE")


def names_the_user(path):
    parts = re.split(r"[\\/]", str(path).lower())
    return "users" in parts or "home" in parts or getpass.getuser().lower() in parts


def by_judge():
    return judge.GrokJudge(bin="/usr/bin/grok").grade("prompt", {"type": "object"})


def by_prototype():
    reply, err = crossfamily_judge.call_grok("prompt")
    if err:
        raise judge.JudgeError(err)
    return reply


class TestGrokHome(unittest.TestCase):
    def setUp(self):
        self.own = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.own, ignore_errors=True)
        with open(os.path.join(self.own, "auth.json"), "w") as f:
            f.write("the sign-in")
        self.calls = []
        for p in (patch.dict(os.environ, {"GROK_HOME": self.own}),
                  patch.object(judge.subprocess, "run", self.start)):
            p.start()
            self.addCleanup(p.stop)

    def start(self, cmd, cwd=None, env=None, **_):
        homes = {k: (env or os.environ).get(k) or os.path.expanduser("~") for k in HOMES}
        self.calls.append({"cmd": cmd, "cwd": cwd or os.getcwd(), "homes": homes,
                           "inside": {k: sorted(os.listdir(p)) for k, p in homes.items()}})
        reply = {"modelUsage": {"grok-4.5": {}}, "structuredOutput": {"expectations": []}}
        return type("R", (), {"returncode": 0, "stdout": json.dumps(reply), "stderr": ""})

    def test_grok_is_shown_no_path_that_names_the_user(self):
        # It tells its model its working folder and the path of every skill in its own home and
        # the user's Claude plugins, so a grading call carried the login name to xAI.
        for ask in (by_judge, by_prototype):
            with self.subTest(ask.__name__):
                del self.calls[:]
                ask()
                call = self.calls[0]
                for path in [call["cwd"], *call["homes"].values()]:
                    self.assertFalse(names_the_user(path), path)
                self.assertEqual(call["inside"],     # still signed in, and no plugins to list
                                 {"GROK_HOME": ["auth.json"], "HOME": [], "USERPROFILE": []})
                self.assertFalse(os.path.lexists(call["homes"]["GROK_HOME"]))   # the link is gone
                self.assertEqual(os.listdir(self.own), ["auth.json"])           # its target is not

    def test_grok_has_no_tool_that_reads_or_connects(self):
        for ask in (by_judge, by_prototype):
            with self.subTest(ask.__name__):
                del self.calls[:]
                ask()
                cmd = self.calls[0]["cmd"]
                self.assertIn("--tools", cmd)
                self.assertEqual(cmd[cmd.index("--tools") + 1], "todo_write")
                self.assertEqual(cmd[cmd.index("--disallowed-tools") + 1], "search_tool,use_tool")

    def test_nothing_goes_to_grok_when_its_home_cannot_be_hidden(self):
        with patch.object(judge.outside_call, "link_folder", side_effect=OSError("no links here")):
            for ask in (by_judge, by_prototype):
                with self.subTest(ask.__name__):
                    with self.assertRaisesRegex(judge.JudgeError, "no links here"):
                        ask()
        self.assertEqual(self.calls, [])

    def test_a_folder_that_names_the_user_is_passed_over(self):
        named = os.path.join(self.own, "home", getpass.getuser())
        os.makedirs(named)
        with patch.object(tempfile, "tempdir", named):
            self.assertFalse(names_the_user(judge.nameless_folder()))
        with patch.object(judge, "work_folders", lambda: [named]):
            with self.assertRaisesRegex(judge.JudgeUnreachable, "GROK_JUDGE_WORKDIR"):
                judge.nameless_folder()

    def test_a_folder_below_a_projects_instructions_is_refused(self):
        with patch.object(judge.outside_call, "work_folder", return_value="/work"), \
                patch.object(judge, "instructions_above", return_value="/CLAUDE.md"):
            with self.assertRaisesRegex(judge.JudgeUnreachable, "CLAUDE.md.*GROK_JUDGE_WORKDIR"):
                judge.nameless_folder()


class TestTheCopy(unittest.TestCase):
    def test_nobody_edited_the_generated_files(self):
        folder = os.path.dirname(os.path.abspath(__file__))
        for name in ("outside_call.py", "outside_call_test.py"):
            with self.subTest(name), open(os.path.join(folder, name), "rb") as f:
                head, said, rest = f.read().replace(b"\r\n", b"\n").split(b"\n", 2)
                self.assertIn(b"GENERATED", head)
                self.assertEqual(said.split()[-1].decode(), hashlib.sha256(rest).hexdigest(),
                                 f"{name} was changed by hand. Put the committed file back (git checkout -- "
                                 f"{name}); a fault in it is mended in its source and copied again")


if __name__ == "__main__":
    unittest.main()
