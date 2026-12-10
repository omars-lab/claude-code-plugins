"""Tests for origin_cases.py on an invented CLAUDE.md."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import origin_cases as o  # noqa: E402

DOC = """# Rules

## Ship small

Open one pull request per feature. (Sam, 2026-10-01: "too many PRs". This came after (a busy day) of twelve merges.)

## Be kind

Say thanks.

## Test first

Write the failing test before the fix.
(Lee, 2026-09-22: "did we add a test?")
"""


class OriginTest(unittest.TestCase):
    def test_sections_and_stories(self):
        secs = {s["heading"]: s for s in o.sections(DOC)}
        self.assertEqual(len(secs["## Ship small"]["stories"]), 1)
        self.assertIn("twelve merges", secs["## Ship small"]["stories"][0], "a nested parenthesis stays inside the story")
        self.assertNotIn("Sam, 2026", secs["## Ship small"]["rule"])
        self.assertEqual(secs["## Be kind"]["stories"], [])
        self.assertEqual(len(secs["## Test first"]["stories"]), 1)

    def test_prepare_writes_batch_in_write_evals_shape(self):
        with tempfile.TemporaryDirectory() as t:
            doc = Path(t) / "CLAUDE.md"
            doc.write_text(DOC)
            self.assertEqual(o.main(["prepare", "--doc", str(doc), "--out-dir", str(Path(t) / "b")]), 0)
            batch = json.loads((Path(t) / "b" / "batch-001.json").read_text())
            self.assertEqual(batch["mode"], "origin-story")
            self.assertEqual([u["args"] for u in batch["uses"]], ["## Ship small", "## Test first"])

    def test_no_stories_fails_loudly(self):
        with tempfile.TemporaryDirectory() as t:
            doc = Path(t) / "CLAUDE.md"
            doc.write_text("# Rules\n\nBe kind.\n")
            self.assertEqual(o.main(["prepare", "--doc", str(doc), "--out-dir", str(Path(t) / "b")]), 2)


if __name__ == "__main__":
    unittest.main()
