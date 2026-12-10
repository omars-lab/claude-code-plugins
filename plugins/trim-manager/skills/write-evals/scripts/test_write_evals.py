"""Tests for write_evals.py with invented uses and answers."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import write_evals as w  # noqa: E402

USE = {"skill": "notes:tidy", "skill_path": "/nowhere/skills/tidy", "how": "tool", "args": "",
       "trigger": "please tidy up the june release notes before the meeting tomorrow morning",
       "after": [{"kind": "typed", "text": "no, keep every date exactly the way it was written in the draft", "signals": []}],
       "signals": ["starts_like_correction"]}

GOOD = {"source": "mined", "prompt": "Clean up last month's changelog for me",
        "expect": [{"kind": "fired", "from": "trigger"},
                   {"kind": "judged", "value": "Leaves dates as they were", "from": "correction", "protects": "## Dates"}]}


class WriteEvalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        (self.t / "uses.jsonl").write_text(json.dumps(USE) + "\n")
        self.batches = self.t / "b"

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self):
        return w.main(["prepare", "--uses", str(self.t / "uses.jsonl"), "--skill", "tidy", "--out-dir", str(self.batches), "--min-cases", "4"])

    def answer(self, cases):
        batch = json.loads((self.batches / "batch-001.json").read_text())
        Path(batch["answers"]).write_text(json.dumps({"cases": cases}))

    def merge(self):
        out = self.t / "data" / "cases.jsonl"
        code = w.main(["merge", "--batches", str(self.batches), "--cases", str(out)])
        return code, [json.loads(l) for l in open(out)] if out.exists() else []

    def test_case_files_must_stay_inside_the_run_folder(self):
        c = {"prompt": "rank docs/backlog.md", "source": "mined", "files": {"../x.md": "a", "/etc/y": "b"},
             "expect": [{"kind": "judged", "value": "ranks it", "from": "expectation"}]}
        problems = w.validate(c)
        self.assertEqual(sum("outside the run folder" in p for p in problems), 2, problems)

    def test_warnings_for_a_prompt_the_folder_cannot_hold(self):
        mac = {"prompt": "Set up a nightly job on my Mac with launchd", "source": "mined", "expect": [{"kind": "judged", "value": "x", "from": "expectation"}]}
        self.assertTrue(any("machine" in x for x in w.warnings(mac)))
        named = {"prompt": "Rank the items in docs/backlog.md and fix scripts/sync.sh", "source": "mined",
                 "files": {"docs/backlog.md": "- a"}, "expect": [{"kind": "judged", "value": "x", "from": "expectation"}]}
        ws = w.warnings(named)
        self.assertTrue(any("scripts/sync.sh" in x for x in ws) and not any("docs/backlog.md" in x for x in ws), ws)
        self.assertEqual(w.warnings({"prompt": "Write a haiku", "source": "mined", "expect": []}), [])
        dot = {"prompt": "Run ./check.sh", "source": "made-up", "files": {"check.sh": "x"}, "expect": []}
        self.assertEqual(w.warnings(dot), [], "./check.sh is the check.sh the case provides")

    def test_prepare_asks_for_top_up(self):
        self.assertEqual(self.prepare(), 0)
        batch = json.loads((self.batches / "batch-001.json").read_text())
        self.assertEqual(batch["make_up"], 3)
        self.assertEqual(len(batch["uses"]), 1)
        self.assertNotIn("skill_path", batch["uses"][0])

    def test_prepare_unknown_skill_fails(self):
        code = w.main(["prepare", "--uses", str(self.t / "uses.jsonl"), "--skill", "nope", "--out-dir", str(self.batches)])
        self.assertEqual(code, 2)

    def test_merge_good_case_gets_id_and_is_idempotent(self):
        self.prepare()
        self.answer([GOOD])
        code, cases = self.merge()
        self.assertEqual(code, 0)
        self.assertEqual(len(cases), 1)
        self.assertTrue(cases[0]["id"].startswith("tidy-"))
        self.assertEqual(cases[0]["skill"], "tidy")
        self.assertIn("held_back", cases[0])
        _, again = self.merge()
        self.assertEqual(len(again), 1)

    def test_merge_refuses_copied_words(self):
        self.prepare()
        copied = dict(GOOD, prompt="please tidy up the june release notes before the meeting tomorrow morning")
        self.answer([copied])
        code, cases = self.merge()
        self.assertEqual(code, 1)
        self.assertEqual(cases, [])

    def test_merge_refuses_bad_shape(self):
        self.prepare()
        self.answer([{"source": "mined", "prompt": "x", "expect": [{"kind": "contains", "value": "(", "from": "trigger"}]},
                     {"source": "guess", "prompt": "y", "expect": []}])
        code, cases = self.merge()
        self.assertEqual(code, 1)
        self.assertEqual(cases, [])

    def test_keep_biting_then_prepare_tops_up_the_shortfall(self):
        self.prepare()
        self.answer([GOOD, dict(GOOD, prompt="Tidy the notes from the spring offsite")])
        _, cases = self.merge()
        out = self.t / "data" / "cases.jsonl"
        proved = self.t / "proved.jsonl"
        proved.write_text("".join(json.dumps(dict(c, bites=(i == 0))) + "\n" for i, c in enumerate(cases)))
        self.assertEqual(w.main(["keep-biting", "--cases", str(out), "--proved", str(proved)]), 0)
        self.assertEqual(len(out.read_text().splitlines()), 1)
        w.main(["prepare", "--uses", str(self.t / "uses.jsonl"), "--skill", "tidy", "--out-dir", str(self.t / "b2"),
                "--min-cases", "4", "--cases", str(out)])
        self.assertEqual(json.loads((self.t / "b2" / "batch-001.json").read_text())["make_up"], 2)

    def test_keep_biting_refuses_unproved_cases(self):
        self.prepare()
        self.answer([GOOD])
        self.merge()
        empty = self.t / "proved.jsonl"
        empty.write_text("")
        self.assertEqual(w.main(["keep-biting", "--cases", str(self.t / "data" / "cases.jsonl"), "--proved", str(empty)]), 2)

    def test_merge_reports_missing_answers(self):
        self.prepare()
        code, _ = self.merge()
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
