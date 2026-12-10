import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import run_hook_ab as r  # noqa: E402


def hook(kind, event="Stop", body="x"):
    return {"type": "attachment", "attachment": {"type": kind, "hookEvent": event, "content": body}}


def tool_call():
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {}}]}}


class HookSignals(unittest.TestCase):
    def test_no_hook(self):
        self.assertEqual(r.hook_signals([tool_call()])[:2], (False, False))

    def test_plain_stop_output_fired_but_not_reached(self):
        self.assertEqual(r.hook_signals([tool_call(), hook("hook_success")])[:2], (True, False))

    def test_blocking_result_reached(self):
        self.assertEqual(r.hook_signals([hook("hook_blocking_error", "PostToolUse")])[:2], (True, True))

    def test_work_after_a_hook_counts_as_reached(self):
        self.assertEqual(r.hook_signals([hook("hook_success"), tool_call()])[:2], (True, True))

    def test_empty_hook_output_is_not_a_firing(self):
        self.assertEqual(r.hook_signals([hook("hook_success", body="")])[:2], (False, False))


class Summary(unittest.TestCase):
    def test_rates_use_latest_good_row(self):
        rows = [
            {"case": "c", "arm": "a", "run": 0, "passed": False, "fired": True, "reached": False, "cost": 0.1, "error": "timeout"},
            {"case": "c", "arm": "a", "run": 0, "passed": True, "fired": True, "reached": True, "cost": 0.2},
            {"case": "c", "arm": "a", "run": 1, "passed": False, "fired": True, "reached": False, "cost": 0.2},
        ]
        t = r.summarize(rows)["c"]["a"]
        self.assertEqual((t["runs"], t["passed"], t["reached"]), (2, 1, 1))


class Arms(unittest.TestCase):
    def test_none(self):
        self.assertEqual(r.parse_arm("none"), ("none", None))

    def test_bad_spec(self):
        with self.assertRaises(SystemExit):
            r.parse_arm("nofolder")

    def test_missing_settings(self):
        with self.assertRaises(SystemExit):
            r.parse_arm("x=/nonexistent")


if __name__ == "__main__":
    unittest.main()
