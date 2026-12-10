"""The planted test: weigh.py must keep the sentence a case depends on and cut the filler."""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_eval  # noqa: E402
import units  # noqa: E402
import weigh  # noqa: E402
from test_run_eval import FAKE  # noqa: E402

SKILL = """---
name: tidy
description: Use when asked to tidy notes.
---

# Tidy

## What to do

Always end with SAY-PASS so the check sees it. Be nice to everyone you meet today.

## Extra

- Prefer short lines.
- Never commit secrets.
"""


class WeighTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        fake = self.t / "claude"
        fake.write_text(FAKE)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        (self.t / "projects").mkdir()
        os.environ.update(TRIM_CLAUDE_BIN=str(fake), FAKE_CALLS=str(self.t / "calls.jsonl"), FAKE_PROJECTS=str(self.t / "projects"))
        self.old, run_eval.PROJECTS = run_eval.PROJECTS, self.t / "projects"
        self.skill = self.t / "tidy"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text(SKILL)
        cases = [
            {"id": "needs-pass", "skill": "tidy", "prompt": "tidy my notes", "follow_ups": [], "held_back": False, "source": "made-up",
             "expect": [{"kind": "judged", "value": "ends with the marker", "from": "expectation", "protects": "Always end with SAY-PASS"}]},
            {"id": "filler", "skill": "tidy", "prompt": "tidy these too", "follow_ups": [], "held_back": False, "source": "made-up",
             "expect": [{"kind": "judged", "value": "ends with the marker", "from": "expectation", "protects": "Be nice to everyone"}]},
            {"id": "always", "skill": "tidy", "prompt": "hello", "follow_ups": [], "held_back": False, "source": "made-up",
             "expect": [{"kind": "not_fired", "from": "trigger"}]},
        ]
        self.cases = self.t / "cases.jsonl"
        self.cases.write_text("".join(json.dumps(c) + "\n" for c in cases))

    def tearDown(self):
        run_eval.PROJECTS = self.old
        for k in ("TRIM_CLAUDE_BIN", "FAKE_CALLS", "FAKE_PROJECTS"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def test_planted_sentences(self):
        out = self.t / "out"
        code = weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                           "--out", str(out), "--runs", "1", "--confirm-runs", "2", "--concurrency", "2", "--min-live-cases", "2"])
        self.assertEqual(code, 0)
        trimmed = (out / "trimmed.md").read_text()
        report = (out / "report.md").read_text()
        self.assertIn("SAY-PASS", trimmed, report)
        self.assertNotIn("Be nice", trimmed, report)
        self.assertIn("sees it.\n\n## Extra\n", trimmed, "cutting a last sentence keeps the paragraph's line break")
        self.assertNotIn("(blank)", report, "blank lines are not units")
        self.assertIn("Never commit secrets", trimmed, "protected lines are never cut")
        self.assertIn("Prefer short lines", trimmed, "no case protects it, so it is untested and stays")
        self.assertIn("name: tidy", trimmed)
        self.assertIn("| untested |", report)
        self.assertIn("| needed |", report)
        self.assertIn("Cases that pass with the whole document cut (left out): 1", report)
        self.assertEqual((self.skill / "SKILL.md").read_text(), SKILL, "the original is never touched")

    def test_nothing_tested_writes_a_report_and_exits_5(self):
        cases = [{"id": "always", "skill": "tidy", "prompt": "hello", "follow_ups": [], "held_back": False, "source": "made-up",
                  "expect": [{"kind": "not_fired", "from": "trigger", "protects": "Always end"}]}]
        self.cases.write_text("".join(json.dumps(c) + "\n" for c in cases))
        out = self.t / "o3"
        with self.assertRaises(SystemExit) as stop:
            weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                        "--out", str(out), "--runs", "1"])
        self.assertEqual(stop.exception.code, 5)
        self.assertIn("Nothing in SKILL.md is tested", (out / "report.md").read_text())

    def test_too_few_live_cases_cuts_nothing(self):
        out = self.t / "o4"
        with self.assertRaises(SystemExit) as stop:
            weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                        "--out", str(out), "--runs", "1", "--min-live-cases", "3"])
        self.assertEqual(stop.exception.code, 5)
        self.assertIn("Too few cases", (out / "report.md").read_text())
        self.assertFalse((out / "trimmed.md").exists(), "no cut is proposed on too little evidence")

    def test_prove_marks_which_cases_bite(self):
        out = self.t / "o5"
        code = weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                           "--out", str(out), "--runs", "1", "--prove"])
        self.assertEqual(code, 0)
        proved = {c["id"]: c["bites"] for c in map(json.loads, (out / "cases.proved.jsonl").read_text().splitlines())}
        self.assertEqual(proved, {"needs-pass": True, "filler": True, "always": False})

    def test_rarely_fires_stops_before_weighing(self):
        cases = [{"id": f"nofire{i}", "skill": "tidy", "prompt": "say only: hello", "follow_ups": [], "held_back": False, "source": "made-up",
                  "expect": [{"kind": "fired", "from": "trigger", "protects": "Always end"}]} for i in range(3)]
        self.cases.write_text("".join(json.dumps(c) + "\n" for c in cases))
        out = self.t / "o6"
        with self.assertRaises(SystemExit) as stop:
            weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                        "--out", str(out), "--runs", "1"])
        self.assertEqual(stop.exception.code, 5)
        self.assertIn("fires too rarely", (out / "report.md").read_text())

    def test_allow_tools_reach_the_runner(self):
        a = weigh.parse(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                         "--out", str(self.t / "o7"), "--allow-tools", "Edit", "Write"])
        _, args = weigh.Weigher(a).variant_dir(set())
        self.assertEqual(args[args.index("--allow-tools"):][:3], ["--allow-tools", "Edit", "Write"])

    def test_every_run_failing_stops_loudly_not_as_rarely_fires(self):
        bad = self.t / "bad-claude"
        bad.write_text("#!/bin/sh\necho 'boom' >&2\nexit 1\n")
        bad.chmod(0o755)
        os.environ["TRIM_CLAUDE_BIN"], old = str(bad), os.environ.get("TRIM_CLAUDE_BIN")
        try:
            with self.assertRaises(SystemExit) as stop:
                weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                            "--out", str(self.t / "o8"), "--runs", "1", "--prove"])
        finally:
            os.environ["TRIM_CLAUDE_BIN"] = old or ""
        self.assertIn("every run failed", str(stop.exception.code))

    def test_unclear_verdicts_are_not_failed_runs(self):
        unclear = {"score": None, "checks": [{"kind": "judged", "pass": None, "verdict": "unclear"}]}
        errored = {"score": None, "checks": [{"kind": "judged", "pass": None, "why": "run errored"}]}
        judge_down = {"score": None, "checks": [{"kind": "judged", "pass": None, "verdict": "judge_failed"}]}
        self.assertFalse(weigh.all_failed([unclear, unclear]))
        self.assertTrue(weigh.all_failed([errored, judge_down]))
        self.assertFalse(weigh.all_failed([errored, unclear]))

    def reword(self, out, bad=False):
        if bad:
            os.environ["FAKE_REWORD_BAD"] = "1"
        try:
            weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                        "--out", str(out), "--runs", "1", "--confirm-runs", "1", "--min-live-cases", "1", "--reword"])
        finally:
            os.environ.pop("FAKE_REWORD_BAD", None)
        return (out / "trimmed.md").read_text(), (out / "report.md").read_text()

    def test_reword_keeps_a_shorter_version_that_still_passes(self):
        trimmed, report = self.reword(self.t / "r1")
        self.assertIn("End with SAY-PASS.", trimmed)
        self.assertNotIn("Always end with SAY-PASS so the check sees it.", trimmed)
        self.assertIn("| shorter works |", report)
        self.assertIn("**Now:** End with SAY-PASS.", report)
        page = (self.t / "r1" / "review.html").read_text()
        self.assertIn('class="new">End with SAY-PASS.', page)
        self.assertIn("proposed cut", page, "the filler sentence shows as a proposed cut")
        self.assertIn("guarded by: needs-pass", page)
        self.assertEqual(page.count('data-unit="'), len(set(page.split('data-unit="')[1:])), "each part appears once")

    def test_reword_refuses_a_shorter_version_that_loses_the_rule(self):
        trimmed, report = self.reword(self.t / "r2", bad=True)
        self.assertIn("Always end with SAY-PASS so the check sees it.", trimmed)
        self.assertNotIn("End politely.", trimmed)
        self.assertNotIn("| shorter works |", report)

    def test_render_swaps_an_atom(self):
        atoms, _ = units.parse("One. Two.\n")
        self.assertEqual(units.render(atoms, set(), {0: "1."}), "1." + "".join(atoms[1:]))

    def test_a_changed_file_on_a_used_out_folder_stops_loudly(self):
        out = self.t / "o9"
        args = ["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                "--out", str(out), "--runs", "1", "--plan"]
        weigh.main(args[:-1] + ["--prove"])
        self.assertTrue((out / "doc.snapshot").exists())
        (self.skill / "SKILL.md").write_text(SKILL + "\nOne more rule.\n")
        with self.assertRaises(SystemExit) as stop:
            weigh.main(args[:-1] + ["--prove"])
        self.assertIn("changed since", str(stop.exception.code))
        self.assertEqual(weigh.main(args[:-1] + ["--prove", "--doc-changed-ok"]), 0)

    def test_a_drop_counts_only_when_every_run_shows_it(self):
        self.assertTrue(weigh.bites([1.0, 1.0], [0.0, 0.5], 0.1))
        self.assertFalse(weigh.bites([1.0, 0.0], [0.0, 0.0], 0.1), "one good run with the file is not a repeat")
        self.assertFalse(weigh.bites([1.0, 1.0], [1.0, 0.0], 0.1), "one bad run without it is not a repeat")
        self.assertFalse(weigh.bites([0.6, 0.6], [0.55, 0.55], 0.1), "a drop smaller than the margin")
        self.assertIsNone(weigh.bites([], [0.0], 0.1))

    def test_review_page_shows_markdown_as_a_reader_sees_it(self):
        import review_page as RP
        out = RP.md("## Fail loud\n**Stop** on `x`, with a log\nline that names the fix.\n- one item\n- two")
        self.assertIn('<span class="h">Fail loud</span>', out)
        self.assertIn("<strong>Stop</strong>", out)
        self.assertIn("<code>x</code>", out)
        self.assertIn("a log line that names", out, "a line wrapped in the source reads as one line")
        self.assertIn("\n- one item\n- two", out, "list items keep their own lines")
        self.assertNotIn("**", out)
        self.assertIn("&lt;b&gt;", RP.md("<b>"), "text is still escaped")

    def test_plan_prints_estimate_without_running(self):
        code = weigh.main(["--doc", str(self.skill / "SKILL.md"), "--skill-dir", str(self.skill), "--cases", str(self.cases),
                           "--out", str(self.t / "o2"), "--plan"])
        self.assertEqual(code, 0)
        self.assertFalse((self.t / "calls.jsonl").exists())

    def test_units_roundtrip_and_protection(self):
        atoms, root = units.parse(SKILL)
        self.assertEqual(units.render(atoms, set()), SKILL)
        prot = [u.label for u in units.walk(root) if u.protected and u.kind == "item"]
        self.assertEqual(prot, ["- Never commit secrets."])


if __name__ == "__main__":
    unittest.main()
