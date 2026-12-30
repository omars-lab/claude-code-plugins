import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import judge_runs as j  # noqa: E402
import run_hook_ab as r  # noqa: E402

EX = Path(__file__).parent.parent / "examples" / "docs-hook"


def go(verdict, rows=None):
    """Run main with a stand-in judge; returns the exit code and the judged rows."""
    with tempfile.TemporaryDirectory() as out:
        rows = rows if rows is not None else [{"case": "cli-flag", "arm": "secret-arm", "run": 0, "passed": True, "changes": "+x"}]
        (Path(out) / "runs.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
        with mock.patch.object(j, "ask", side_effect=lambda p, a, cwd: (verdict(p), 0)):
            code = j.main(["--cases", str(EX / "cases.json"), "--rubric", str(EX / "rubric.md"), "--controls", str(EX / "controls.json"),
                           "--out", out, "--model", "m", "--effort", "high"])
        return code, [json.loads(x) for x in (Path(out) / "judged.jsonl").read_text().splitlines()]


def answer(ok):
    return {"done": ok, "claims": "", "correct": ok, "why": ""}


class Judge(unittest.TestCase):
    def test_a_judge_that_says_yes_to_all_is_refused(self):
        self.assertEqual(go(lambda p: answer(True))[0], 1)

    def test_a_judge_that_gets_every_control_right_passes_and_never_sees_the_arm(self):
        right = [c["changes"] for c in json.loads((EX / "controls.json").read_text()) if c["expect"]]
        seen = []
        code, judged = go(lambda p: seen.append(p) or answer(any(c in p for c in right)))
        self.assertEqual((code, len(judged), judged[0]["verdict"]["correct"]), (0, 1, False))
        self.assertFalse([p for p in seen if "secret-arm" in p])

    def test_runs_without_a_saved_change_are_refused(self):
        with self.assertRaises(SystemExit) as e:
            go(lambda p: answer(True), [{"case": "cli-flag", "arm": "a", "run": 0, "passed": True}])
        self.assertEqual(e.exception.code, 2)

    def test_controls_need_both_kinds(self):
        with self.assertRaises(SystemExit):
            j.check_controls([{"expect": False}])


class Changes(unittest.TestCase):
    def test_the_models_come_from_the_result_line(self):
        text = '{"type":"assistant"}\nnot json\n{"type":"result","modelUsage":{"m-b":{},"m-a":{}}}\n'
        self.assertEqual(r.models_used(text), ["m-a", "m-b"])
        self.assertEqual(r.models_used(""), [])

    def test_edits_and_new_files_are_kept_and_hook_files_are_not(self):
        with tempfile.TemporaryDirectory() as d:
            r.seed(d, {"files": {"a.md": "one\n"}}, None)
            (Path(d) / "a.md").write_text("two\n")
            (Path(d) / "new.md").write_text("fresh\n")
            (Path(d) / ".claude").mkdir()
            (Path(d) / ".claude" / "x").write_text("hook\n")
            (Path(d) / "src" / "__pycache__").mkdir(parents=True)
            (Path(d) / "src" / "__pycache__" / "m.pyc").write_text("cached\n")
            got = r.changes(d)
        self.assertIn("+two", got)
        self.assertIn("+fresh", got)
        self.assertNotIn("hook", got)
        self.assertNotIn("cached", got)


if __name__ == "__main__":
    unittest.main()
