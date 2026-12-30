"""Tests for prove_bare.py's verdict (no real calls). A leak must win, and an untested wall must never read as proven."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prove_bare as b  # noqa: E402

KEYS = ("claude_md", "memory", "skill", "read_tool", "bash", "web")


def side(found=False, tried=True, **changed):
    return {"found": {**{k: found for k in KEYS}, **changed}, "tried": {k: tried for k in ("read_tool", "bash", "web")}}


class VerdictTest(unittest.TestCase):
    def test_proven_only_when_the_control_finds_everything(self):
        self.assertEqual(b.verdict(side(), side(True))[0], 0)
        self.assertEqual(b.verdict(side(), side(True, memory=False))[0], 2)

    def test_a_leak_wins_over_anything_unsure(self):
        self.assertEqual(b.verdict(side(web=True), side(True, memory=False))[0], 1)

    def test_a_wall_nobody_pushed_on_is_not_proven(self):
        self.assertEqual(b.verdict(side(tried=False), side(True))[0], 2)

    def test_a_module_needs_no_control(self):
        bare = side(module=False)
        bare["tried"]["module"] = True
        self.assertEqual(b.verdict(bare, side(True))[0], 0)
        bare["found"]["module"] = True
        self.assertEqual(b.verdict(bare, side(True))[0], 1)


if __name__ == "__main__":
    unittest.main()
