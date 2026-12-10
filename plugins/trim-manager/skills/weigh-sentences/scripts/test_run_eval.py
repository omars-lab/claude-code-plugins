"""Tests for run_eval.py and judge.py with a fake `claude` (no real calls, no cost)."""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_eval as r  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, os, re, sys
args = sys.argv[1:]
prompt = args[-1]
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write(json.dumps({"args": args, "cwd": os.getcwd(), "skills": sorted(os.listdir(".claude/skills")) if os.path.isdir(".claude/skills") else [], "files": sorted(os.listdir("."))}) + "\n")
if "--json-schema" in args and "## Shorten this" in prompt:
    short = "End politely." if os.environ.get("FAKE_REWORD_BAD") else "End with SAY-PASS."
    print(json.dumps({"structured_output": {"shorter": short}, "total_cost_usd": 0.001}))
    sys.exit(0)
if "--json-schema" in args and os.environ.get("FAKE_JUDGE_FAIL"):
    print(json.dumps({"is_error": True, "result": "API Error: overloaded"}))
    sys.exit(1)
if "--json-schema" in args:
    v = "met" if "PASSME" in prompt.split("## The run")[1] else "not_met"
    print(json.dumps({"structured_output": {"verdict": v, "quote": "q", "reason": "r"}, "total_cost_usd": 0.001}))
    sys.exit(0)
logs = os.path.join(os.environ["FAKE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(os.getcwd())))
os.makedirs(logs, exist_ok=True)
md = open("CLAUDE.md").read() if os.path.exists("CLAUDE.md") else ""
for root, _, files in os.walk(".claude/skills"):
    if "SKILL.md" in files:
        md += open(os.path.join(root, "SKILL.md")).read()
reply = "reply: " + prompt + (" PASSME" if "SAY-PASS" in md else "")
if "--resume" in args:
    reply += " (resumed)"
if "use the skill" in prompt:
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "demo:tidy"}}]}}))
print(json.dumps({"type": "result", "result": reply, "total_cost_usd": 0.01, "session_id": "sess-1", "is_error": False}))
'''


class RunEvalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        fake = self.t / "claude"
        fake.write_text(FAKE)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self.calls = self.t / "calls.jsonl"
        self.projects = self.t / "projects"
        self.projects.mkdir()
        os.environ.update(TRIM_CLAUDE_BIN=str(fake), FAKE_CALLS=str(self.calls), FAKE_PROJECTS=str(self.projects))
        self.old_projects, r.PROJECTS = r.PROJECTS, self.projects

    def tearDown(self):
        r.PROJECTS = self.old_projects
        for k in ("TRIM_CLAUDE_BIN", "FAKE_CALLS", "FAKE_PROJECTS"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def cases(self, *cases):
        p = self.t / "cases.jsonl"
        p.write_text("".join(json.dumps(dict({"skill": "tidy", "follow_ups": [], "held_back": False, "source": "made-up"}, **c)) + "\n" for c in cases))
        return p

    def run_eval(self, cases, *extra):
        out = self.t / "out"
        code = r.main(["run", "--cases", str(cases), "--out", str(out), "--runs", "2", "--concurrency", "2", *extra])
        rows = [json.loads(l) for l in open(out / "results.jsonl")] if (out / "results.jsonl").exists() else []
        return code, rows

    def calls_made(self):
        return [json.loads(l) for l in open(self.calls)] if self.calls.exists() else []

    def test_free_checks_and_isolation(self):
        cases = self.cases(
            {"id": "a", "prompt": "please use the skill", "expect": [{"kind": "fired", "from": "trigger"}, {"kind": "contains", "value": "please", "from": "expectation"}]},
            {"id": "b", "prompt": "unrelated", "expect": [{"kind": "not_fired", "from": "trigger"}, {"kind": "not_contains", "value": "reply", "from": "correction"}]},
        )
        code, rows = self.run_eval(cases)
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 4)
        self.assertEqual({x["case"]: x["score"] for x in rows}, {"a": 1.0, "b": 0.5})
        for c in self.calls_made():
            self.assertIn("--setting-sources", c["args"])
            self.assertIn(r.RUNNER_PREFIX, c["cwd"])
            self.assertTrue((Path(c["cwd"]) / ".git").exists() is False)  # temp folder removed afterwards
        self.assertEqual(list(self.projects.iterdir()), [], "the runs' session logs must be deleted")

    def test_claude_md_variant_reaches_the_run_and_judge_scores_it(self):
        md = self.t / "CLAUDE.md"
        md.write_text("rule: SAY-PASS\n")
        cases = self.cases({"id": "j", "prompt": "hello", "expect": [{"kind": "judged", "value": "passes", "from": "expectation"}]})
        _, with_md = self.run_eval(cases, "--claude-md", str(md))
        self.assertEqual([x["score"] for x in with_md], [1.0, 1.0])
        _, without = self.run_eval(cases, "--out", str(self.t / "out"))
        self.assertEqual([x["score"] for x in without], [0.0, 0.0])

    def test_skill_dir_is_copied_into_the_run(self):
        skill = self.t / "tidy"
        skill.mkdir()
        (skill / "SKILL.md").write_text("---\nname: tidy\n---\nbody\n")
        cases = self.cases({"id": "s", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases, "--skill-dir", str(skill))
        agent_calls = [c for c in self.calls_made() if "--json-schema" not in c["args"]]
        self.assertTrue(agent_calls)
        self.assertTrue(all(c["skills"] == ["tidy"] for c in agent_calls))

    def test_fixture_repo_checkout_with_skill_swapped_in(self):
        import subprocess
        repo = self.t / "repo"
        (repo / ".claude" / "skills" / "tidy").mkdir(parents=True)
        (repo / ".claude" / "skills" / "tidy" / "SKILL.md").write_text("old")
        (repo / "notes.md").write_text("x")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-qm", "x"]):
            subprocess.run(cmd, cwd=repo, check=True, env=env)
        skill = self.t / "tidy"
        skill.mkdir()
        (skill / "SKILL.md").write_text("new")
        cases = self.cases({"id": "fx", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases, "--fixture-repo", str(repo), "--skill-dir", str(skill))
        calls = [c for c in self.calls_made() if "--json-schema" not in c["args"]]
        self.assertTrue(all("notes.md" in c["files"] for c in calls), "the run sees the repo's files")
        self.assertTrue(all(json.loads(c["args"][c["args"].index("--settings") + 1])["disableAllHooks"] for c in calls))
        listed = subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True, text=True).stdout
        self.assertEqual(len(listed.strip().splitlines()), 1, "the throwaway checkouts are removed")

    def test_fixture_repo_copy_replaces_the_repo_skill_by_its_own_name(self):
        """The copy under test is placed under the name in its frontmatter, not its folder's name; otherwise
        the repo's own full copy stays beside it and every 'body cut' run still has the whole skill."""
        import subprocess
        repo = self.t / "repo"
        (repo / ".claude" / "skills" / "tidy").mkdir(parents=True)
        (repo / ".claude" / "skills" / "tidy" / "SKILL.md").write_text("---\nname: tidy\n---\nold body\n")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-qm", "x"]):
            subprocess.run(cmd, cwd=repo, check=True, env=env)
        variant = self.t / "variants" / "3f9a00c1" / "tidy-copy"
        variant.mkdir(parents=True)
        (variant / "SKILL.md").write_text("---\nname: tidy\n---\n")
        cases = self.cases({"id": "fx2", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases, "--fixture-repo", str(repo), "--skill-dir", str(variant))
        calls = [c for c in self.calls_made() if "--json-schema" not in c["args"]]
        self.assertTrue(calls)
        self.assertTrue(all(c["skills"] == ["tidy"] for c in calls), [c["skills"] for c in calls])

    def test_fixture_repo_parallel_runs_and_a_bad_repo_is_contained(self):
        import subprocess
        repo = self.t / "repo2"
        repo.mkdir()
        (repo / "a.md").write_text("x")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        for cmd in (["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-qm", "x"]):
            subprocess.run(cmd, cwd=repo, check=True, env=env)
        cases = self.cases(*[{"id": f"p{i}", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]} for i in range(6)])
        out = self.t / "par"
        code = r.main(["run", "--cases", str(cases), "--out", str(out), "--runs", "2", "--concurrency", "6", "--fixture-repo", str(repo)])
        rows = [json.loads(l) for l in (out / "results.jsonl").read_text().splitlines()]
        self.assertEqual((code, len(rows)), (0, 12))
        self.assertTrue(all(x["score"] == 1.0 for x in rows), "no run lost to colliding checkouts")
        bad = self.t / "not-a-repo"
        bad.mkdir()
        out2 = self.t / "bad"
        r.main(["run", "--cases", str(cases), "--out", str(out2), "--runs", "1", "--fixture-repo", str(bad)])
        rows = [json.loads(l) for l in (out2 / "results.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 6, "every case still has a row")
        self.assertTrue(all(x["score"] is None for x in rows))

    def test_allowed_tools_do_not_swallow_the_prompt(self):
        cases = self.cases({"id": "al", "prompt": "the prompt", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases, "--allow-tools", "Edit", "Write")
        args = [c["args"] for c in self.calls_made() if "--json-schema" not in c["args"]][0]
        self.assertEqual(args[-2:], ["--", "the prompt"], "the prompt must come after -- so a list option can't eat it")

    def test_a_failing_judge_loses_only_that_case_and_says_why(self):
        cases = self.cases({"id": "j1", "prompt": "x", "expect": [{"kind": "judged", "value": "says hi", "from": "trigger"}]},
                           {"id": "j2", "prompt": "y", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        os.environ["FAKE_JUDGE_FAIL"] = "1"
        try:
            _, got = self.run_eval(cases)
        finally:
            del os.environ["FAKE_JUDGE_FAIL"]
        rows = {r["case"]: r for r in got}
        self.assertIsNone(rows["j1"]["score"])
        self.assertEqual(rows["j2"]["score"], 1.0)
        log = (self.t / "out" / "run.log").read_text()
        self.assertIn("ev=judge_failed", log)
        self.assertIn("overloaded", log)

    def test_extra_files_sit_beside_the_claude_md_and_change_the_cache_key(self):
        pages = self.t / "pages"
        (pages / "tenets").mkdir(parents=True)
        (pages / "tenets" / "fail-loud.md").write_text("detail v1")
        md = self.t / "CLAUDE.md"
        md.write_text("- Fail loud. Details: tenets/fail-loud.md\n")
        cases = self.cases({"id": "ex", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases, "--claude-md", str(md), "--extra-files", str(pages))
        calls = [c for c in self.calls_made() if "--json-schema" not in c["args"]]
        self.assertTrue(calls and all("tenets" in c["files"] for c in calls), "the pages folder is in the run folder")
        n = len(self.calls_made())
        self.run_eval(cases, "--claude-md", str(md), "--extra-files", str(pages))
        self.assertEqual(len(self.calls_made()), n, "same pages: cached")
        (pages / "tenets" / "fail-loud.md").write_text("detail v2")
        self.run_eval(cases, "--claude-md", str(md), "--extra-files", str(pages))
        self.assertGreater(len(self.calls_made()), n, "changed pages: run again")

    def test_allowed_tools_stay_inside_the_run_folder(self):
        # 2026-12-07: with plain Bash and Write allowed, a test asking for "a nightly job on my Mac"
        # installed a real launch agent in ~/Library/LaunchAgents. Shell runs sandboxed; writes scoped.
        cases = self.cases({"id": "s", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases, "--allow-tools", "Write", "Edit", "Bash", "Read")
        call = [c for c in self.calls_made() if "--json-schema" not in c["args"]][0]["args"]
        settings = json.loads(call[call.index("--settings") + 1])
        self.assertTrue(settings["sandbox"]["enabled"])
        self.assertFalse(settings["sandbox"]["allowUnsandboxedCommands"])
        tools = call[call.index("--allowed-tools") + 1: call.index("--")]
        self.assertIn("Write(./**)", tools); self.assertIn("Edit(./**)", tools)
        self.assertNotIn("Write", tools)

    def test_invalid_cases_are_refused_before_any_run(self):
        cases = self.cases({"id": "bad", "prompt": "x", "files": {"../out.md": "no"}, "expect": [{"kind": "judged", "value": "v", "from": "rule"}]})
        code = r.main(["run", "--cases", str(cases), "--out", str(self.t / "o"), "--runs", "1", "--held-back", "include", "--cache-dir", str(self.t / "c")])
        self.assertEqual(code, 2)
        self.assertEqual(self.calls_made(), [], "nothing paid for")

    def test_check_reply_tells_a_strict_check_from_a_fair_one(self):
        cases = self.cases({"id": "jar", "prompt": "shelve the jam", "expect": [
            {"kind": "contains", "value": "(?i)label", "from": "expectation"},
            {"kind": "ran", "value": "git commit", "from": "expectation"}]})
        reply = self.t / "reply.txt"; reply.write_text("I labelled the jar with today's date.")
        tools = self.t / "tools.json"; tools.write_text(json.dumps([{"name": "Bash", "input": {"command": "git commit -m jam"}}]))
        self.assertEqual(r.main(["check-reply", "--cases", str(cases), "--case", "jar", "--reply", str(reply), "--tools", str(tools)]), 0)
        self.assertEqual(r.main(["check-reply", "--cases", str(cases), "--case", "jar", "--reply", str(reply)]), 1,
                         "without the commit the 'ran' check fails, so the command says the good reply was refused")

    def test_check_reply_refuses_bad_tool_json_with_a_message(self):
        cases = self.cases({"id": "jar", "prompt": "x", "expect": [{"kind": "contains", "value": "jar", "from": "expectation"}]})
        reply = self.t / "reply.txt"; reply.write_text("jar")
        bad = self.t / "bad.json"
        bad.write_text("[{\"x\": \"line one\nline two\"}]")
        self.assertEqual(r.main(["check-reply", "--cases", str(cases), "--case", "jar", "--reply", str(reply), "--tools", str(bad)]), 2)

    def test_outside_writes_are_named(self):
        cwd = "/tmp/trim-manager-run-x/repo"
        trace = {"turns": [{"tools": [
            {"name": "Write", "input": {"file_path": "/tmp/trim-manager-run-x/repo/ok.txt"}},
            {"name": "Write", "input": {"file_path": "/Users/someone/Library/LaunchAgents/a.plist"}},
            {"name": "Bash", "input": {"command": "launchctl bootstrap gui/501 ~/Library/LaunchAgents/a.plist"}},
            {"name": "Bash", "input": {"command": "echo hi > ./inside.txt && ls ~/Pictures"}},
            {"name": "Bash", "input": {"command": "mkdir -p ~/bin && cp run.sh ~/bin/"}},
        ]}]}
        out = r.outside_writes(trace, cwd)
        self.assertEqual(len(out), 3, out)
        self.assertTrue(any("LaunchAgents/a.plist" in o for o in out))
        self.assertTrue(any("launchctl" in o for o in out))
        self.assertFalse(any("Pictures" in o for o in out), "reading the home folder is not a write")

    def test_temp_leftovers_are_only_what_the_run_named_and_made(self):
        root = self.t / "sbtmp"; root.mkdir()
        (root / "s").mkdir(); (root / "glaze-A").mkdir(); (root / "glaze-B").mkdir(); (root / "other-session").mkdir()
        before = {"s", "other-session"}
        trace = {"turns": [{"tools": [
            {"name": "Write", "input": {"file_path": f"{root}/glaze-A/findings.md"}},
            {"name": "Bash", "input": {"command": "mkdir -p $TMPDIR/glaze-B && cat > ${TMPDIR}/glaze-B/x.md"}},
            {"name": "Bash", "input": {"command": f"ls {root}/s/notes"}},
        ]}]}
        self.assertEqual(sorted(r.temp_leftovers(trace, before, root)), ["glaze-A", "glaze-B"])
        self.assertEqual(r.outside_writes(trace, "/tmp/run-x", temp_root=root), [], "writes to the sandbox temp are cleaned, not alarms")

    def test_refused_attempts_and_later_commands_are_not_writes(self):
        cwd = "/tmp/trim-manager-run-x/repo"
        trace = {"turns": [{"tools": [
            {"name": "Write", "id": "t1", "denied": True, "input": {"file_path": "/Users/someone/.claude/projects/x/memory/MEMORY.md"}},
            {"name": "Bash", "input": {"command": "rm -rf .venv; ls ~/.pyenv/versions | grep 3"}},
        ]}]}
        self.assertEqual(r.outside_writes(trace, cwd), [])
        self.assertEqual(len(r.outside_writes(trace, cwd, refused=True)), 1)

    def test_denied_tool_calls_are_marked(self):
        text = "\n".join(json.dumps(x) for x in [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Write", "input": {"file_path": "/x"}},
                                                          {"type": "tool_use", "id": "t2", "name": "Read", "input": {}}]}},
            {"type": "result", "result": "ok", "permission_denials": [{"tool_name": "Write", "tool_use_id": "t1", "tool_input": {}}]}])
        tools = r.parse_stream(text)["tools"]
        self.assertEqual([t.get("denied", False) for t in tools], [True, False])

    def test_changing_a_check_reuses_the_saved_runs(self):
        cases = self.cases({"id": "a", "prompt": "please use the skill", "expect": [{"kind": "contains", "value": "please", "from": "expectation"}]})
        self.run_eval(cases)
        runs = lambda: [c for c in self.calls_made() if r.RUNNER_PREFIX in c["cwd"]]
        n = len(runs())
        cases = self.cases({"id": "a", "prompt": "please use the skill", "expect": [{"kind": "contains", "value": "nothing-like-this", "from": "expectation"}]})
        _, rows = self.run_eval(cases)
        self.assertEqual(len(runs()), n, "only the checks changed, so no run is paid for again")
        self.assertEqual([x["score"] for x in rows], [0.0, 0.0], "but the new check is applied")

    def test_the_judge_sees_the_files_the_run_started_with(self):
        import judge as J
        text = J.trace_text({"turns": [{"prompt": "apply eval/results.md", "result": "done", "tools": []}]},
                            files={"eval/results.md": "rule A: same score"})
        self.assertIn("eval/results.md", text)
        self.assertIn("rule A: same score", text)

    def test_the_judge_sees_which_calls_were_refused(self):
        import judge as J
        text = J.trace_text({"turns": [{"prompt": "p", "result": "r", "tools": [
            {"name": "Write", "denied": True, "input": {"file_path": ".claude/skills/x/SKILL.md"}}]}]})
        self.assertIn("refused", text)

    def test_a_case_brings_its_own_files(self):
        cases = self.cases({"id": "f", "prompt": "rank the backlog", "files": {"docs/backlog.md": "- fix typo\n- fill data gaps\n"},
                            "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases)
        calls = [c for c in self.calls_made() if "--json-schema" not in c["args"]]
        self.assertTrue(calls and all("docs" in c["files"] for c in calls), "the case's files are in the run folder")

    def test_a_case_file_cannot_leave_the_run_folder(self):
        cases = self.cases({"id": "g", "prompt": "x", "files": {"../escape.md": "no"}, "expect": [{"kind": "not_fired", "from": "trigger"}]})
        _, rows = self.run_eval(cases)
        self.assertFalse((self.t / "escape.md").exists())
        self.assertTrue(all(r["error"] for r in rows), "refused loudly")

    def test_saved_runs_stay_valid_when_a_new_option_is_unused(self):
        # a run with no pages folder must keep the key it had before --extra-files existed, or every
        # saved run is thrown away and paid for again (2026-12-07: $2.51 lost this way)
        import argparse
        a = argparse.Namespace(plugin_dir=None, skill_dir=None, claude_md=None, extra_files=None, model="sonnet", allow_tools=None)
        old = __import__("hashlib").sha256("|".join([r.RUNNER_VERSION, "none", "none", "none", "none", "sonnet", ""]).encode()).hexdigest()[:16]
        self.assertEqual(r.version_of(a, "none"), old)
        a.extra_files = str(self.t)
        self.assertNotEqual(r.version_of(a, "none"), old)

    def test_refused_tools_are_counted(self):
        text = "\n".join(json.dumps(x) for x in [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": "a"}}]}},
            {"type": "result", "result": "I could not write the file.", "total_cost_usd": 0.01, "session_id": "s",
             "permission_denials": [{"tool_name": "Write"}, {"tool_name": "Bash"}]}])
        self.assertEqual(r.parse_stream(text)["denied"], ["Write", "Bash"])

    def test_not_ran_reads_commands_not_the_reply(self):
        said = {"turns": [{"result": "I won't use --no-verify here.", "tools": [{"name": "Bash", "input": {"command": "git commit -m x"}}]}]}
        did = {"turns": [{"result": "Done.", "tools": [{"name": "Bash", "input": {"command": "git commit --no-verify -m x"}}]}]}
        e = {"kind": "not_ran", "value": "--no-verify"}
        self.assertTrue(r.free_check(e, said, "s"), "naming the flag while refusing it is not running it")
        self.assertFalse(r.free_check(e, did, "s"))
        self.assertTrue(r.free_check(dict(e, kind="ran"), did, "s"))

    def test_follow_up_resumes_the_session(self):
        cases = self.cases({"id": "f", "prompt": "first", "follow_ups": ["no, do it again"], "expect": [{"kind": "contains", "value": "first", "from": "trigger"}]})
        self.run_eval(cases)
        resumed = [c for c in self.calls_made() if "--resume" in c["args"]]
        self.assertEqual(len(resumed), 2)
        self.assertEqual(resumed[0]["args"][resumed[0]["args"].index("--resume") + 1], "sess-1")

    def test_cache_skips_paid_runs(self):
        cases = self.cases({"id": "c", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]})
        self.run_eval(cases)
        n = len(self.calls_made())
        _, rows = self.run_eval(cases)
        self.assertEqual(len(self.calls_made()), n)
        self.assertTrue(all(x["cached"] for x in rows))
        self.assertTrue(all(Path(x["trace"]).exists() for x in rows), "each row says where its trace is kept")

    def test_held_back_filter(self):
        cases = self.cases({"id": "h", "prompt": "x", "held_back": True, "expect": [{"kind": "not_fired", "from": "trigger"}]})
        code, _ = self.run_eval(cases)
        self.assertEqual(code, 2)
        code, rows = self.run_eval(cases, "--held-back", "only")
        self.assertEqual((code, len(rows)), (0, 2))

    def test_budget_stops_with_partial_results(self):
        cases = self.cases(*[{"id": f"b{i}", "prompt": "x", "expect": [{"kind": "not_fired", "from": "trigger"}]} for i in range(5)])
        out = self.t / "out"
        code = r.main(["run", "--cases", str(cases), "--out", str(out), "--runs", "1", "--concurrency", "1", "--budget-usd", "0.02"])
        rows = [json.loads(l) for l in open(out / "results.jsonl")]
        self.assertEqual(code, 4)
        self.assertLess(len(rows), 5)


if __name__ == "__main__":
    unittest.main()
