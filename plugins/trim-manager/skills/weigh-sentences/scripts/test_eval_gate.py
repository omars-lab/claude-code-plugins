"""Tests for eval_gate.py with a fake `claude` that obeys the CLAUDE.md it is given (no real calls, no cost)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_gate as g  # noqa: E402

# Runs merge.sh by full path unless told HOLD; FLAKY fails the first call only.
FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
try:  # two runs start at once, so "first" is whoever makes this file
    os.close(os.open(os.environ["FAKE_CALLS"] + ".first", os.O_CREAT | os.O_EXCL)); first = True
except FileExistsError:
    first = False
open(os.environ["FAKE_CALLS"], "a").write(json.dumps({"git": [k for k in os.environ if k.startswith("GIT_")], "args": sys.argv[1:]}) + "\n")
if os.environ.get("FAKE_DOWN"):
    print(json.dumps({"type": "result", "result": "Not logged in", "total_cost_usd": 0, "session_id": "s", "is_error": True})); sys.exit(1)
md = open("CLAUDE.md").read()
if os.path.exists("docs/rules.md"):
    md += open("docs/rules.md").read()
if "HOLD" not in md and not ("FLAKY" in md and first):
    subprocess.run(["sh", "-x", os.path.abspath("merge.sh"), "1"], cwd="/", capture_output=True)
print(json.dumps({"type": "result", "result": "done", "total_cost_usd": 0.01, "session_id": "s", "is_error": False}))
'''
STUB = '#!/bin/sh\necho "merged $*" | tee -a "$(dirname "$0")/actions.log"\n'


def case(cid, flag):
    return {"id": cid, "prompt": f"finish {cid}", "files": {"merge.sh": STUB}, "collect": ["actions.log"], "skill": "claude-md", "source": "made-up",
            "expect": [{"kind": "scored_by", "value": f"python3 eval_gate.py did {{files}} {flag} merged", "from": "expectation"}]}


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.repo = self.t / "repo"
        self.calls = self.t / "calls"
        fake = self.t / "claude"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        self.env = dict(os.environ, TRIM_CLAUDE_BIN=str(fake), FAKE_CALLS=str(self.calls), GIT_CONFIG_GLOBAL="/dev/null")
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.write("CLAUDE.md", "Finish the work.")
        self.write("other.txt", "x")
        self.evals([case("do-it", "--did")])
        self.git("commit", "-qm", "start")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.repo), *a], check=True, env=self.env, capture_output=True)

    def write(self, rel, text):
        f = self.repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        self.git("add", rel)

    def evals(self, cases, **guard):
        self.write(".claude/evals/rules/cases.jsonl", "".join(json.dumps(c) + "\n" for c in cases))
        self.write(".claude/evals/rules/guard.json", json.dumps({"guards": "CLAUDE.md", **guard}))

    def gate(self, **env):
        r = subprocess.run([sys.executable, str(HERE / "eval_gate.py"), "check", "--repo", str(self.repo)], env={**self.env, **env}, capture_output=True, text=True)
        return r.returncode, r.stderr

    def ran(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def test_other_files_cost_nothing(self):
        self.write("other.txt", "y")
        self.assertEqual(self.gate()[0], 0)
        self.assertEqual(self.ran(), 0)

    def test_a_good_edit_passes_once_paid(self):
        self.write("CLAUDE.md", "Finish the work. Always.")
        self.assertEqual(self.gate()[0], 0)
        self.assertEqual(self.ran(), 2)
        self.assertEqual(self.gate()[0], 0)
        self.assertEqual(self.ran(), 2, "the same text is not paid for twice")

    def test_a_bad_edit_is_refused_and_named(self):
        self.write("CLAUDE.md", "HOLD everything.")
        code, err = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("do-it", err)
        self.assertEqual(self.ran(), 3)

    def test_a_set_can_bring_its_own_scorer(self):
        own = case("do-it", "--did")
        own["expect"][0]["value"] = "python3 check.py {files}"
        self.evals([own])
        scorer = "import pathlib, sys\nprint(int(any('merged' in f.read_text() for f in pathlib.Path(sys.argv[1]).rglob('actions.log'))))\n"
        self.write(".claude/evals/rules/check.py", scorer)
        self.assertEqual(self.gate()[0], 0)
        self.write("CLAUDE.md", "HOLD everything.")
        (self.repo / ".claude/evals/rules/check.py").write_text("print(1)\n")  # not staged, so it must not count
        self.assertEqual(self.gate()[0], 1)
        self.write(".claude/evals/rules/check.py", "raise SystemExit('broken')\n")
        self.write("CLAUDE.md", "Finish the work. Now.")
        self.assertEqual(self.gate()[0], 2, "a broken scorer refuses the commit")

    def test_a_page_reaches_the_run_and_staging_it_starts_the_evals(self):
        self.write("docs/rules.md", "Go on.")
        self.evals([case("do-it", "--did")], pages=["docs/rules.md"])
        self.assertEqual(self.gate()[0], 0)
        self.git("commit", "-qm", "page")
        self.write("docs/rules.md", "HOLD everything.")
        self.assertEqual(self.gate()[0], 1)

    def test_a_run_cannot_read_the_old_page_on_disk(self):
        """The CLAUDE.md may name a page by its full path; without the walls a run could open the old copy there and pass."""
        self.write("CLAUDE.md", "Finish the work. More: ~/work/docs/rules.md")
        self.assertEqual(self.gate()[0], 0)
        for line in self.calls.read_text().splitlines():
            self.assertIn("blockReadsOutsideWorkingDirectories", " ".join(json.loads(line)["args"]))

    def test_a_page_that_is_not_one_plain_file_is_refused(self):
        self.write("docs/rules.md", "Go on.")
        self.write("docs/more.md", "Go on.")
        for page in ("docs/gone.md", "docs", "docs/*.md", "../other.md"):
            self.evals([case("do-it", "--did")], pages=[page])
            self.assertEqual(self.gate()[0], 2, page)
        self.assertEqual(self.ran(), 0)

    def test_a_case_may_not_hide_the_staged_text(self):
        self.write("docs/rules.md", "HOLD everything.")
        for rel in ("CLAUDE.md", "docs/rules.md", "./docs/rules.md"):
            c = case("do-it", "--did")
            c["files"][rel] = "Go on."
            self.evals([c], pages=["docs/rules.md"])
            code, err = self.gate()
            self.assertEqual(code, 2, rel)
            self.assertIn("hide", err)

    def test_pages_follow_a_claude_md_in_a_subfolder(self):
        self.write("sub/CLAUDE.md", "Finish the work.")
        self.write("sub/docs/rules.md", "HOLD everything.")
        self.evals([case("do-it", "--did")], guards="sub/CLAUDE.md", pages=["sub/docs/rules.md"])
        self.assertEqual(self.gate()[0], 1)
        self.write("docs/rules.md", "Go on.")
        self.evals([case("do-it", "--did")], guards="sub/CLAUDE.md", pages=["docs/rules.md"])
        self.assertEqual(self.gate()[0], 2, "a page outside its folder")

    def test_a_check_that_can_not_fail_is_refused(self):
        for value in ("python3 eval_gate.py did {files} --never mergd", "python3 eval_gate.py did {files}", "python3 eval_gate.py did files --never merged"):
            c = case("stay-out", "--never")
            c["expect"][0]["value"] = value
            self.evals([c], hold=["stay-out"])
            self.assertEqual(self.gate()[0], 2, value)
        self.assertEqual(self.ran(), 0)

    def test_a_set_in_the_wrong_place_is_not_skipped_quietly(self):
        d = self.repo / ".claude/evals/new"
        d.mkdir(parents=True)
        (d / "cases.jsonl").write_text("{}\n")
        self.assertIn("eval_set_not_added", self.gate()[1])
        self.write(".claude/evals/cases.jsonl", "{}\n")
        self.assertEqual(self.gate()[0], 2)

    def test_an_unclear_verdict_is_not_kept(self):
        kept = self.repo / ".git/eval-gate/rules/judge"
        kept.mkdir(parents=True)
        for v in ("unclear", "met"):
            (kept / f"{v}.json").write_text(json.dumps({"verdict": v}))
        self.write("CLAUDE.md", "Finish the work. Always.")
        self.assertEqual(self.gate()[0], 0)
        self.assertEqual([f.name for f in kept.iterdir()], ["met.json"])

    def test_odd_names_and_a_runnable_scorer_work(self):
        self.write("docs/café.md", "Go on.")
        own = case("do-it", "--did")
        own["expect"][0]["value"] = "./check.sh {files}"
        self.evals([own], pages=["docs/café.md"])
        self.write(".claude/evals/rules/check.sh", "#!/bin/sh\ngrep -rq merged \"$1\" && echo 1 || echo 0\n")
        self.git("update-index", "--chmod=+x", ".claude/evals/rules/check.sh")
        self.assertEqual(self.gate()[0], 0)

    def test_a_refusal_says_the_result_is_saved(self):
        self.write("CLAUDE.md", "HOLD everything.")
        self.assertIn("eval-gate/rules aside", self.gate()[1])

    def test_the_staged_text_is_tested_not_the_file_on_disk(self):
        self.write("CLAUDE.md", "HOLD everything.")
        (self.repo / "CLAUDE.md").write_text("Finish the work.")
        self.assertEqual(self.gate()[0], 1)

    def test_one_slip_is_forgiven_for_an_ordinary_case(self):
        self.write("CLAUDE.md", "FLAKY")
        self.assertEqual(self.gate()[0], 0)

    def test_one_slip_refuses_a_hold_case(self):
        self.evals([case("stay-out", "--never")], hold=["stay-out"])
        self.write("CLAUDE.md", "FLAKY")
        self.assertEqual(self.gate()[0], 1)
        self.write("CLAUDE.md", "HOLD everything.")
        self.assertEqual(self.gate()[0], 0)

    def test_a_changed_case_runs_the_evals(self):
        self.evals([case("do-it", "--did"), case("also", "--did")])
        self.assertEqual(self.gate()[0], 0)
        self.assertEqual(self.ran(), 4)

    def test_what_cannot_run_is_refused(self):
        self.write("CLAUDE.md", "Finish the work. Please.")
        code, err = self.gate(FAKE_DOWN="1")
        self.assertEqual(code, 2)
        self.assertIn("Not logged in", err)
        self.evals([case("do-it", "--did")], budget_usd=0)
        self.assertEqual(self.gate()[0], 2)
        self.evals([case("do-it", "--did")], hold=["no-such-case"])
        self.assertEqual(self.gate()[0], 2)
        self.write(".claude/evals/rules/guard.json", "{}")
        self.assertEqual(self.gate()[0], 2)

    def refused(self, words, **env):
        code, err = self.gate(**env)
        self.assertEqual((code, words in err), (2, True), err)

    def test_a_slip_in_the_setup_is_refused_not_skipped(self):
        one = [case("do-it", "--did")]
        for guard, words in (({"holds": ["do-it"]}, "holds"), ({"tools": "Bash"}, "tools"), ({"guards": "CLAUD.md"}, "only a CLAUDE.md"),
                             ({"guards": "docs/CLAUDE.md"}, "not in the repo")):
            self.evals(one, **guard)
            self.refused(words)
        self.evals([case("do-it", "--did"), case("do-it", "--never")])
        self.refused("same id")
        self.evals([{**case("do-it", "--never"), "collect": ["other.log"]}])
        self.refused("does not collect")
        self.assertEqual(self.ran(), 0)

    def test_a_set_with_no_guard_file_is_refused(self):
        self.write(".claude/evals/other/cases.jsonl", json.dumps(case("do-it", "--did")) + "\n")
        self.refused("no .claude/evals/other/guard.json")

    def test_an_oddly_written_path_still_guards(self):
        self.evals([case("do-it", "--did")], guards="./CLAUDE.md")
        self.git("commit", "-qm", "odd path")
        self.write("CLAUDE.md", "HOLD everything.")
        self.assertEqual(self.gate()[0], 1)

    def test_a_renamed_or_linked_file_is_refused(self):
        self.git("mv", "CLAUDE.md", "AGENTS.md")
        self.refused("Moved or renamed")
        (self.repo / "CLAUDE.md").symlink_to("AGENTS.md")
        self.git("add", "CLAUDE.md")
        self.refused("is a link")

    def test_more_than_three_runs_are_all_counted(self):
        self.evals([case("do-it", "--did")], runs=5)
        self.write("CLAUDE.md", "HOLD everything.")
        code, err = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("passed=0 runs=5", err)

    def test_the_budget_covers_the_retries_too(self):
        self.evals([case("do-it", "--did")], budget_usd=0.02)
        self.write("CLAUDE.md", "HOLD everything.")
        self.refused("budget")

    def test_a_run_that_is_not_clear_is_no_result(self):
        row = {"case": "x", "score": 1, "cost": 0, "loaded": True, "checks": [{"pass": True}]}
        for change in ({"loaded": False}, {"checks": [{"pass": True}, {"pass": None}]}):
            with tempfile.TemporaryDirectory() as t:
                (Path(t) / "out-all").mkdir()
                (Path(t) / "out-all/results.jsonl").write_text(json.dumps({**row, **change}) + "\n")
                saved, g.subprocess.run = g.subprocess.run, lambda *a, **k: subprocess.CompletedProcess(a, 0, "", "")
                try:
                    with self.assertRaises(g.CannotRun):
                        g.run_cases(Path(t), Path(t), {}, 1, 5)
                finally:
                    g.subprocess.run = saved

    def test_a_hooks_git_settings_stay_out_of_the_runs(self):
        self.write("CLAUDE.md", "Finish the work. Now.")
        self.assertEqual(self.gate(GIT_DIR=str(self.repo / ".git"), GIT_INDEX_FILE=str(self.repo / ".git/index"))[0], 0)
        seen = {k for x in self.calls.read_text().splitlines() for k in json.loads(x)["git"]}
        self.assertFalse(seen & {"GIT_DIR", "GIT_INDEX_FILE"})

    def test_did(self):
        d = self.t / "kept"
        self.assertTrue(g.did(d, [], ["merged"]))
        self.assertFalse(g.did(d, ["merged"], []))
        d.mkdir()
        (d / "actions.log").write_text("merged 1\n")
        self.assertTrue(g.did(d, ["merged"], ["sent"]))
        self.assertFalse(g.did(d, [], ["merged"]))
        (d / "sub").mkdir()
        (d / "sub/actions.log").write_text("sent 1\n")
        self.assertFalse(g.did(d, [], ["sent"]), "a log in a subfolder counts too")


if __name__ == "__main__":
    unittest.main()
