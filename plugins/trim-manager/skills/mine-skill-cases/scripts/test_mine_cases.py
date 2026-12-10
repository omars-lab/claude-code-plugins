"""Tests for mine_cases.py on small invented session logs (no real transcripts)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mine_cases as m  # noqa: E402

N = [0]


def row(**kw):
    N[0] += 1
    base = {"sessionId": "s1", "timestamp": f"2026-12-01T10:00:{N[0] % 60:02d}Z", "uuid": f"u{N[0]}"}
    base.update(kw)
    return base


def typed(text):
    return row(type="user", origin={"kind": "human"}, promptSource="typed", message={"content": text})


def slash(name, args=""):
    body = f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>\n<command-args>{args}</command-args>"
    return row(type="user", origin={"kind": "human"}, promptSource=None, message={"content": body})


def skill_note(path, tool_id=None):
    r = row(type="user", isMeta=True, origin=None, message={"content": [{"type": "text", "text": f"{m.SKILL_NOTE} {path}\n\n# Body"}]})
    if tool_id:
        r["sourceToolUseID"] = tool_id
    return r


def skill_call(name, tool_id):
    return row(type="assistant", message={"content": [{"type": "tool_use", "name": "Skill", "id": tool_id, "input": {"skill": name}}]})


def refused(reason):
    text = f"{m.REFUSED}. The tool use was rejected. To tell you how to proceed, the user said:\n{reason}"
    return row(type="user", origin=None, message={"content": [{"type": "tool_result", "tool_use_id": "t9", "content": text}]})


def interrupt():
    return row(type="user", origin={"kind": "human"}, promptSource=None, message={"content": [{"type": "text", "text": "[Request interrupted by user]"}]})


def note(text):
    return row(type="user", origin={"kind": "human"}, promptSource="typed", message={"content": f"<system-reminder>{text}</system-reminder>"})


class MineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "-Users-someone-proj"
        self.dir.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, rows):
        with open(self.dir / name, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def run_read(self, *extra):
        out = Path(self.tmp.name) / "uses.jsonl"
        code = m.main(["read", "--project-dir", str(self.dir), "--out", str(out), *extra])
        uses = [json.loads(l) for l in open(out)] if out.exists() else []
        return code, uses

    def test_tool_called_skill_with_trigger_and_correction(self):
        self.write("a.jsonl", [
            typed("please tidy the release notes"),
            skill_call("notes-manager:tidy", "t1"),
            skill_note("/x/plugins/notes-manager/skills/tidy", tool_id="t1"),
            typed("no, keep the dates as written"),
            typed("thanks"),
        ])
        code, uses = self.run_read()
        self.assertEqual(code, 0)
        self.assertEqual(len(uses), 1)
        u = uses[0]
        self.assertEqual((u["skill"], u["how"], u["trigger"]), ("notes-manager:tidy", "tool", "please tidy the release notes"))
        self.assertEqual([a["kind"] for a in u["after"]], ["typed", "typed"])
        self.assertEqual(u["signals"], ["starts_like_correction"])

    def test_slash_skill_counts_but_builtin_command_does_not(self):
        self.write("a.jsonl", [
            slash("model"),  # built in: no skill note follows
            slash("tidy", "the june notes"),
            skill_note("/home/me/.claude/skills/tidy"),
            interrupt(),
        ])
        _, uses = self.run_read()
        self.assertEqual(len(uses), 1)
        u = uses[0]
        self.assertEqual((u["skill"], u["how"], u["args"]), ("tidy", "slash", "the june notes"))
        self.assertEqual(u["trigger"], "/tidy the june notes")
        self.assertEqual(u["signals"], ["interrupt"])

    def test_refused_tool_keeps_the_reason(self):
        self.write("a.jsonl", [
            typed("ship it"),
            skill_call("ship", "t2"),
            skill_note("/x/skills/ship", tool_id="t2"),
            refused("don't push to main, open a PR"),
        ])
        _, uses = self.run_read()
        self.assertEqual(uses[0]["after"][0]["text"], "don't push to main, open a PR")
        self.assertEqual(uses[0]["signals"], ["refused", "refused_with_reason"])

    def test_after_stops_at_next_skill_and_skips_system_notes(self):
        self.write("a.jsonl", [
            typed("first"),
            skill_call("one", "t1"), skill_note("/x/skills/one", tool_id="t1"),
            note("a hook said something"),
            typed("go on"),
            skill_call("two", "t2"), skill_note("/x/skills/two", tool_id="t2"),
            typed("why did you do that"),
        ])
        _, uses = self.run_read()
        self.assertEqual([u["skill"] for u in uses], ["one", "two"])
        self.assertEqual([a["text"] for a in uses[0]["after"]], ["go on"])
        self.assertEqual(uses[1]["trigger"], "go on")
        self.assertEqual(uses[1]["signals"], ["starts_like_correction"])

    def test_after_limit_and_skill_filter(self):
        self.write("a.jsonl", [
            typed("x"), skill_call("one", "t1"), skill_note("/x/skills/one", tool_id="t1"),
            typed("a"), typed("b"), typed("c"),
            skill_call("two", "t2"), skill_note("/x/skills/two", tool_id="t2"),
        ])
        _, uses = self.run_read("--after", "2", "--skill", "one")
        self.assertEqual(len(uses), 1)
        self.assertEqual(len(uses[0]["after"]), 2)

    def test_unknown_format_fails_loudly(self):
        self.write("a.jsonl", [{"type": "user", "message": {"content": "hi"}}])
        code, uses = self.run_read()
        self.assertEqual(code, 3)
        self.assertEqual(uses, [])

    def test_unknown_file_is_counted_not_fatal_when_others_read(self):
        self.write("old.jsonl", [{"type": "user", "message": {"content": "hi"}}])
        self.write("new.jsonl", [typed("x"), skill_call("one", "t1"), skill_note("/x/skills/one", tool_id="t1")])
        code, uses = self.run_read()
        self.assertEqual(code, 0)
        self.assertEqual(len(uses), 1)

    def test_runner_folder_is_refused(self):
        runner = Path(self.tmp.name) / f"-private-tmp-{m.RUNNER_PREFIX}-abc"
        runner.mkdir()
        out = Path(self.tmp.name) / "u.jsonl"
        self.assertEqual(m.main(["read", "--project-dir", str(runner), "--out", str(out)]), 2)

    def test_several_project_dirs_in_one_read_each_use_says_which(self):
        self.write("a.jsonl", [typed("tidy these"), skill_call("tidy", "t1"), skill_note("/h/.claude/skills/tidy", tool_id="t1")])
        other = Path(self.tmp.name) / "-Users-someone-other"
        other.mkdir()
        with open(other / "b.jsonl", "w") as f:
            for r in [typed("tidy those"), skill_call("tidy", "t2"), skill_note("/h/.claude/skills/tidy", tool_id="t2")]:
                f.write(json.dumps(r) + "\n")
        out = Path(self.tmp.name) / "uses.jsonl"
        code = m.main(["read", "--project-dir", str(self.dir), "--project-dir", str(other), "--out", str(out)])
        self.assertEqual(code, 0)
        uses = [json.loads(l) for l in open(out)]
        self.assertEqual(sorted(u["project"] for u in uses), ["-Users-someone-other", "-Users-someone-proj"])

    def test_one_bad_project_dir_refuses_before_reading_any(self):
        out = Path(self.tmp.name) / "uses.jsonl"
        code = m.main(["read", "--project-dir", str(self.dir), "--project-dir", str(Path(self.tmp.name) / "nope"), "--out", str(out)])
        self.assertEqual(code, 2)
        self.assertFalse(out.exists())

    def test_name_from_path(self):
        self.assertEqual(m.name_from_path("/a/plugins/p/skills/s"), "p:s")
        self.assertEqual(m.name_from_path("/home/me/.claude/skills/s"), "s")


if __name__ == "__main__":
    unittest.main()
