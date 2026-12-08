"""Tests for session_stalls.py against a made-up session log (fixtures/example-session.jsonl).

Run: python3 -m unittest -q test_session_stalls   (from this folder), or make test-session-manager.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import session_stalls as ss  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "example-session.jsonl")
SENTINEL = "SENTINEL_PRIVATE_TEXT"


def stall(rep, kind, label):
    return next((s for s in rep["stalls"] if s["kind"] == kind and s["label"] == label), None)


class Analyse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = ss.analyse(FIXTURE)

    def test_duplicate_tool_use_counted_once(self):
        self.assertEqual(self.rep["tool_calls"], 20)

    def test_long_waits_grouped_by_command_words(self):
        push = stall(self.rep, "waited", "Bash(git push)")
        self.assertEqual((push["count"], push["minutes"], push["likely_slow_command"]), (1, 4.0, 0))
        bg = stall(self.rep, "waited", "Bash(npm test)")
        self.assertEqual(bg["likely_slow_command"], 1)

    def test_short_calls_are_not_waits(self):
        self.assertIsNone(stall(self.rep, "waited", "TaskCreate"))

    def test_questions(self):
        q = stall(self.rep, "asked_person", "AskUserQuestion, ExitPlanMode")
        self.assertEqual((q["count"], q["minutes"]), (3, 6.5))

    def test_error_kinds(self):
        self.assertEqual(self.rep["errors_by_kind"], {
            "command_failed": 2, "hook_block": 3, "other": 1, "path_denied": 1,
            "refused_by_person": 1, "tool_error": 1})
        self.assertEqual(stall(self.rep, "hook_block", "TaskUpdate")["count"], 3)
        self.assertIsNotNone(stall(self.rep, "refused_by_person", "Bash(make deploy)"))

    def test_ranked_by_score(self):
        scores = [s["score"] for s in self.rep["stalls"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_permission_modes_collapsed_in_order(self):
        self.assertEqual(self.rep["permission_modes"], ["default", "auto", "plan"])

    def test_circles(self):
        c = self.rep["circles"]
        self.assertEqual(c["questions_before_first_plan_or_task"], 2)
        self.assertTrue(c["has_plan_or_task"])
        self.assertEqual(c["files_edited_most"][0], {"file": "docs/notes.md", "edits": 3, "reverts": 1})
        self.assertEqual(c["edits_that_undo_an_earlier_edit"], 1)

    def test_same_named_files_counted_apart(self):
        files = {f["file"]: f["edits"] for f in self.rep["circles"]["files_edited_most"]}
        self.assertEqual(files[".../one/SKILL.md"], 1)
        self.assertEqual(files[".../two/SKILL.md"], 1)

    def test_exit_plan_mode_is_not_a_question_before_the_plan(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            for i, name in enumerate(["AskUserQuestion", "ExitPlanMode", "AskUserQuestion"]):
                fh.write(json.dumps({"type": "assistant", "timestamp": f"2026-01-05T10:0{i}:00Z",
                                     "message": {"content": [{"type": "tool_use", "id": f"x{i}", "name": name, "input": {}}]}}) + "\n")
        try:
            c = ss.analyse(fh.name)["circles"]
        finally:
            os.unlink(fh.name)
        self.assertEqual(c["questions_before_first_plan_or_task"], 1)


class Labels(unittest.TestCase):
    def test_bash_label(self):
        cases = {
            "git push origin main": "Bash(git push)",
            "cd /x/y && FOO=1 BAR=2 make test": "Bash(make test)",
            "/usr/local/bin/gh pr view 3": "Bash(gh pr)",
            "git -C /some/dir push": "Bash(git push)",
            "make -s check": "Bash(make check)",
            "python3 /abs/path/script.py --flag": "Bash(python3)",
            "": "Bash",
            "'quoted thing'": "Bash(?)",
            "cat secretname": "Bash(cat)",
            'export PATH="/x/bin:$PATH" && node run.mjs': "Bash(node)",
            "ls private-folder": "Bash(ls)",
        }
        for cmd, want in cases.items():
            self.assertEqual(ss.bash_label(cmd), want, cmd)

    def test_project_dir(self):
        self.assertEqual(ss.project_dir_for("/home/a.b/my_repo", "/r"), "/r/projects/-home-a-b-my-repo")


class NeverPrintsText(unittest.TestCase):
    def run_cli(self, *args):
        p = subprocess.run([sys.executable, os.path.join(HERE, "session_stalls.py"), "--session", FIXTURE, *args],
                           capture_output=True, text=True, check=True)
        return p.stdout, p.stderr

    def test_text_output(self):
        out, err = self.run_cli()
        self.assertNotIn(SENTINEL, out + err)

    def test_json_output(self):
        out, err = self.run_cli("--json")
        self.assertNotIn(SENTINEL, out + err)
        json.loads(out)


class DefaultLog(unittest.TestCase):
    def test_newest_log_for_folder(self):
        with tempfile.TemporaryDirectory() as root:
            pdir = ss.project_dir_for("/home/example/project", root)
            os.makedirs(pdir)
            for i, name in enumerate(["old.jsonl", "new.jsonl"]):
                path = os.path.join(pdir, name)
                open(path, "w").close()
                os.utime(path, (1000 + i, 1000 + i))
            old = os.environ.get("CLAUDE_CONFIG_DIR")
            os.environ["CLAUDE_CONFIG_DIR"] = root
            try:
                self.assertEqual(os.path.basename(ss.newest_log("/home/example/project")), "new.jsonl")
                with self.assertRaises(SystemExit):
                    ss.newest_log("/home/example/other")
            finally:
                if old is None:
                    del os.environ["CLAUDE_CONFIG_DIR"]
                else:
                    os.environ["CLAUDE_CONFIG_DIR"] = old


if __name__ == "__main__":
    unittest.main()
