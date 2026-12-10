#!/usr/bin/env python3
"""Find every time a skill was used in one project's Claude Code sessions, with what led to it
and what the person said right after.

    mine_cases.py read  --project-dir ~/.claude/projects/<dir> [--project-dir <another>] --out uses.jsonl [--skill NAME] [--since YYYY-MM-DD] [--after 3]
    mine_cases.py stats --uses uses.jsonl
    mine_cases.py selftest

A skill "use" is the hidden note Claude Code adds when a skill loads: a user row with
isMeta true whose text starts "Base directory for this skill: <path>". That note appears
whether Claude called the Skill tool or the person typed /skill, and never for built-in
commands such as /model. The row before it says which of the two it was.

For each use it keeps: the last thing the person typed before it (the trigger), and the
next few things the person did after it, until the next skill loads: a typed message, an
interrupt, or a refused tool call with the reason they gave. Those are where corrections
live. Each is tagged with simple signals ("starts with no", "interrupt", "refused"); an
agent decides later what was really a correction.

The session log format is not published. When a file has user rows but none carries the
"origin" field this reads people's turns by, it is counted and warned about (ev=format_unknown),
never read as "nothing happened"; if no file at all can be read, it stops.

Logs: one line per event to stderr in the ev= shape.
"""
import argparse
import collections
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

SKILL_NOTE = "Base directory for this skill:"
TYPED_SOURCES = ("typed", "queued", "suggestion_accepted")
RUNNER_PREFIX = "trim-manager-run"  # folders the test runner makes; their logs are ours, not the person's
COMMAND_NAME = re.compile(r"<command-name>\s*/?(.*?)\s*</command-name>", re.S)
COMMAND_ARGS = re.compile(r"<command-args>\s*(.*?)\s*</command-args>", re.S)
INTERRUPT = re.compile(r"^\[Request interrupted by user")
REFUSED = "The user doesn't want to proceed with this tool use"
REFUSED_REASON = re.compile(r"the user said:\s*(.*)\Z", re.S)
CORRECTION_START = re.compile(
    r"^\s*(no\b|nope|don'?t|do not|stop|wrong|why\b|instead|actually|not that|that'?s not|undo|revert|wait\b|hmm)",
    re.I,
)
KEEP_CHARS = 2000


def log(ev, **kv):
    parts = [dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), f"pid={os.getpid()}", f"ev={ev}"]
    for k, v in kv.items():
        v = str(v)
        parts.append(f'{k}="{v}"' if (" " in v or not v) else f"{k}={v}")
    print(" ".join(parts), file=sys.stderr)


def text_of(row):
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and isinstance(b.get("text"), str):
                out.append(b["text"])
            elif b.get("type") == "tool_result":
                c = b.get("content")
                if isinstance(c, list):
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                if isinstance(c, str):
                    out.append(c)
        return "\n".join(out)
    return ""


def has_tool_result(row):
    content = (row.get("message") or {}).get("content")
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


def skill_calls(row):
    """Skill tool calls in an assistant row: {tool_use_id: skill name}."""
    content = (row.get("message") or {}).get("content")
    out = {}
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Skill":
                name = (b.get("input") or {}).get("skill")
                if isinstance(name, str):
                    out[b.get("id")] = name
    return out


def name_from_path(path):
    """plugins/<plugin>/skills/<skill> → plugin:skill; .../skills/<skill> → skill."""
    parts = Path(path.strip()).parts
    if "skills" in parts:
        i = len(parts) - 1 - parts[::-1].index("skills")
        skill = parts[i + 1] if i + 1 < len(parts) else ""
        if i >= 2 and parts[i - 2] == "plugins":
            return f"{parts[i - 1]}:{skill}"
        return skill
    return Path(path.strip()).name


def classify(row):
    """What a user row is, for this tool: ('skill', path) | ('typed', text) | ('slash', (name, args))
    | ('interrupt', text) | ('refused', reason) | (None, None)."""
    if row.get("type") != "user":
        return None, None
    text = text_of(row)
    if row.get("isMeta"):
        if text.startswith(SKILL_NOTE):
            return "skill", text[len(SKILL_NOTE):].split("\n", 1)[0].strip()
        return None, None
    if has_tool_result(row):
        if REFUSED in text:
            m = REFUSED_REASON.search(text)
            return "refused", (m.group(1).strip() if m else "")
        return None, None
    stripped = text.lstrip()
    if INTERRUPT.match(stripped):
        return "interrupt", stripped.split("\n", 1)[0]
    name = COMMAND_NAME.search(text)
    if name:
        args = COMMAND_ARGS.search(text)
        return "slash", (name.group(1), args.group(1) if args else "")
    origin = row.get("origin")
    if isinstance(origin, dict) and origin.get("kind") == "human" and row.get("promptSource") in TYPED_SOURCES:
        if stripped.startswith(("<task-notification", "<system-reminder", "<local-command")):
            return None, None
        return "typed", text.strip()
    return None, None


def signals_for(kind, text):
    if kind == "interrupt":
        return ["interrupt"]
    if kind == "refused":
        return ["refused"] + (["refused_with_reason"] if text else [])
    if kind == "typed" and CORRECTION_START.match(text):
        return ["starts_like_correction"]
    return []


def read_file(path, after_n, want_skill):
    """Skill uses in one log file, and whether the file's format was recognised."""
    rows = []
    users = with_origin = 0
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"user"' not in line and '"Skill"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            if row.get("type") == "user":
                users += 1
                if "origin" in row:
                    with_origin += 1
            rows.append(row)
    if users and not with_origin:
        return [], False

    uses, open_uses = [], []
    last_typed, last_slash, pending_tool = None, None, {}
    for row in rows:
        if row.get("type") == "assistant":
            pending_tool.update(skill_calls(row))
            continue
        kind, val = classify(row)
        if kind is None:
            continue
        if kind == "skill":
            open_uses = []
            tool_id = row.get("sourceToolUseID")
            how, args, name = "slash", "", name_from_path(val)
            if tool_id and tool_id in pending_tool:
                how, name = "tool", pending_tool.pop(tool_id)
            elif last_slash:
                args = last_slash[1]
            if want_skill and want_skill not in (name, name.split(":")[-1]):
                last_slash = None
                continue
            use = {
                "session": row.get("sessionId") or path.stem,
                "file": path.name,
                "ts": row.get("timestamp"),
                "skill": name,
                "skill_path": val,
                "how": how,
                "args": args[:KEEP_CHARS],
                "trigger": (last_typed or "")[:KEEP_CHARS],
                "after": [],
                "signals": [],
            }
            uses.append(use)
            open_uses = [use]
            last_slash = None
            continue
        if kind == "slash":
            last_slash = val
            last_typed = f"/{val[0]} {val[1]}".strip()
            continue
        text = val if isinstance(val, str) else ""
        for use in open_uses:
            if len(use["after"]) < after_n:
                sig = signals_for(kind, text)
                use["after"].append({"kind": kind, "text": text[:KEEP_CHARS], "ts": row.get("timestamp"), "signals": sig})
                use["signals"] = sorted(set(use["signals"]) | set(sig))
        if kind == "typed":
            last_typed = text
    return uses, True


def cmd_read(a):
    projects = [Path(os.path.expanduser(d)) for d in a.project_dir]
    for project in projects:  # check every folder before reading any, so a typo doesn't leave half a file
        if not project.is_dir():
            log("error", msg=f"no such project folder: {project}. List them with: ls ~/.claude/projects")
            return 2
        if RUNNER_PREFIX in project.name:
            log("error", msg=f"{project.name} holds the test runner's own sessions, not a person's; pick the real project folder")
            return 2
    since = dt.datetime.fromisoformat(a.since).replace(tzinfo=dt.timezone.utc).timestamp() if a.since else None
    files = [(project, path) for project in projects for path in sorted(project.glob("*.jsonl"))]
    total, unknown, read = 0, 0, 0
    with open(a.out, "w", encoding="utf-8") as out:
        for i, (project, path) in enumerate(files, 1):
            if since and path.stat().st_mtime < since:
                continue
            uses, ok = read_file(path, a.after, a.skill)
            if not ok:
                unknown += 1
                log("format_unknown", file=path.name, msg="user rows carry no origin field; this file was not read")
                continue
            read += 1
            for u in uses:
                out.write(json.dumps(dict(u, project=project.name), ensure_ascii=False) + "\n")
            total += len(uses)
            if i % 50 == 0:
                log("progress", files=i, of=len(files), uses=total)
    log("done", files_read=read, files_unknown=unknown, uses=total, out=a.out)
    if read == 0 and unknown:
        log("error", msg="no file in these folders is in a format this tool knows; the session log format may have changed. Update classify() in mine_cases.py")
        return 3
    return 0


def cmd_stats(a):
    per = collections.defaultdict(lambda: collections.Counter())
    for line in open(a.uses, encoding="utf-8"):
        u = json.loads(line)
        c = per[u["skill"]]
        c["uses"] += 1
        c[u["how"]] += 1
        if u["signals"]:
            c["with_signal"] += 1
    print(f"{'skill':48} {'uses':>5} {'tool':>5} {'slash':>5} {'signal':>6}")
    for skill, c in sorted(per.items(), key=lambda kv: -kv[1]["uses"]):
        print(f"{skill[:48]:48} {c['uses']:5} {c['tool']:5} {c['slash']:5} {c['with_signal']:6}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("--project-dir", required=True, action="append", help="a folder under ~/.claude/projects; give it once per repo to mine several together")
    r.add_argument("--out", required=True)
    r.add_argument("--skill")
    r.add_argument("--since")
    r.add_argument("--after", type=int, default=3, help="how many of the person's next actions to keep per use")
    s = sub.add_parser("stats")
    s.add_argument("--uses", required=True)
    sub.add_parser("selftest")
    a = p.parse_args(argv)
    if a.cmd == "read":
        return cmd_read(a)
    if a.cmd == "stats":
        return cmd_stats(a)
    if a.cmd == "selftest":
        import unittest
        here = Path(__file__).resolve().parent
        sys.path.insert(0, str(here))
        suite = unittest.defaultTestLoader.discover(str(here), pattern="test_mine_cases.py")
        return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
