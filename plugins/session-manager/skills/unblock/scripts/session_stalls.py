#!/usr/bin/env python3
"""Find what kept one Claude Code session slow or waiting on the person.

Reads one session log (~/.claude/projects/<project>/<session>.jsonl) and prints ranked counts
with short labels: calls that waited a long time for a result, calls the person refused, calls a
hook or a tool's own rule blocked, questions asked, permission-mode changes, and signs of going in
circles (files edited many times, edits that undo an earlier edit, questions before any plan).

It never prints message text, tool output or error text. A Bash call is labelled by its first
one or two words (`git push`, `make`), a file by its path relative to the session's folder.

Usage:
  session_stalls.py                      # newest log of the current folder's project
  session_stalls.py --session <path>     # one log
  session_stalls.py --json               # machine output
  session_stalls.py --wait-min 2         # what counts as a long wait, in minutes (default 2)

Python 3 standard library only. Read-only. Logs ev= lines to stderr.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
QUESTION_TOOLS = {"AskUserQuestion", "ExitPlanMode"}
# Tools whose long gaps are their own work, not a prompt.
LONG_RUNNING_TOOLS = {"Agent", "Task", "Monitor", "WebFetch", "WebSearch"}
SUBCOMMAND = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# A leading `cd <dir> &&` or `export VAR=value &&` is setup, not the command.
CD_PREFIX = re.compile(r"^\s*(cd\s+\S+|export(\s+[A-Za-z_][A-Za-z0-9_]*=\S*)+)\s*(&&|;)\s*")
# Commands whose second word is an argument (a file, a pattern, a URL), not a subcommand.
# Their label stays one word, so it never carries a name and a rule built from it is not too narrow.
ONE_WORD_COMMANDS = {"ls", "cat", "grep", "rg", "echo", "cd", "mkdir", "rm", "cp", "mv", "head",
                     "tail", "sed", "awk", "find", "touch", "open", "printf", "wc", "sort", "jq",
                     "less", "chmod", "curl", "diff", "stat", "file", "test", "sleep", "kill"}


def log(ev, **kv):
    parts = [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), f"pid={os.getpid()}", f"ev={ev}"]
    parts += [f"{k}={v}" for k, v in kv.items()]
    print(" ".join(parts), file=sys.stderr)


def project_dir_for(cwd, root):
    """Claude Code names a project's folder after its path, with every other character a dash."""
    return os.path.join(root, "projects", re.sub(r"[^A-Za-z0-9]", "-", cwd))


def newest_log(cwd):
    root = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    pdir = project_dir_for(cwd, root)
    if not os.path.isdir(pdir):
        raise SystemExit(f"no session logs for this folder: {pdir} is missing. Pass --session <path>.")
    logs = [os.path.join(pdir, f) for f in os.listdir(pdir) if f.endswith(".jsonl")]
    if not logs:
        raise SystemExit(f"no .jsonl session logs in {pdir}. Pass --session <path>.")
    return max(logs, key=os.path.getmtime)


def parse_ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def bash_label(command):
    """First word of the command (a path becomes its basename), plus the second if it is a plain
    subcommand word. Leading VAR=value, `cd <dir> &&` and `export VAR=value &&` are skipped. Never more than that."""
    cmd = command or ""
    while True:
        stripped = CD_PREFIX.sub("", cmd, count=1)
        if stripped == cmd:
            break
        cmd = stripped
    words = cmd.split()
    while words and ENV_ASSIGN.match(words[0]):
        words.pop(0)
    if not words:
        return "Bash"
    first = os.path.basename(words[0]) or words[0]
    if not SUBCOMMAND.match(first):
        first = "?"
    label = first
    rest = words[1:]
    # Skip global options before the subcommand (`git -C <dir> push`, `make -s test`).
    while rest and rest[0].startswith("-"):
        opt = rest.pop(0)
        if opt in ("-C", "-c") and rest:
            rest.pop(0)
    if first not in ONE_WORD_COMMANDS and rest and SUBCOMMAND.match(rest[0]):
        label += " " + rest[0]
    return f"Bash({label})"


def tool_label(name, inp):
    if name == "Bash":
        return bash_label(inp.get("command"))
    return name


def result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def error_kind(text):
    t = text.strip()
    if "doesn't want to proceed with this tool use" in t:
        return "refused_by_person"
    if re.match(r"^\w+(:\S+)? hook error", t):
        return "hook_block"
    if t.startswith("Error: Access denied"):
        return "path_denied"
    if t.startswith("<tool_use_error>"):
        return "tool_error"
    if re.match(r"^Exit code \d+", t):
        return "command_failed"
    return "other"


def rel_path(path, cwd):
    """For printing only: relative to the session's folder, else the last two parts."""
    if not path:
        return "?"
    if cwd and path.startswith(cwd.rstrip("/") + "/"):
        return path[len(cwd.rstrip("/")) + 1:]
    parent = os.path.basename(os.path.dirname(path))
    return f".../{parent}/{os.path.basename(path)}" if parent else os.path.basename(path)


def analyse(path, wait_min=2.0):
    uses = {}          # id -> dict(name, label, ts, background, timeout_s, order)
    results = {}       # id -> dict(ts, is_error, kind)
    modes = []
    cwd = None
    order = 0
    lines = 0
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            lines += 1
            try:
                e = json.loads(raw)
            except json.JSONDecodeError:
                continue
            t = e.get("type")
            if cwd is None and e.get("cwd"):
                cwd = e["cwd"]
            if t == "permission-mode":
                m = e.get("permissionMode")
                if m and (not modes or modes[-1] != m):
                    modes.append(m)
                continue
            msg = e.get("message")
            if not isinstance(msg, dict) or not isinstance(msg.get("content"), list):
                continue
            ts = parse_ts(e.get("timestamp"))
            for c in msg["content"]:
                if not isinstance(c, dict):
                    continue
                if t == "assistant" and c.get("type") == "tool_use" and c.get("id") not in uses:
                    inp = c.get("input") or {}
                    order += 1
                    uses[c["id"]] = {
                        "name": c.get("name", "?"),
                        "label": tool_label(c.get("name", "?"), inp),
                        "ts": ts,
                        "background": bool(inp.get("run_in_background")),
                        "timeout_s": (inp.get("timeout") or 0) / 1000,
                        "order": order,
                        "file": inp.get("file_path") or inp.get("notebook_path"),
                        "old": inp.get("old_string"),
                        "new": inp.get("new_string"),
                    }
                elif t == "user" and c.get("type") == "tool_result" and c.get("tool_use_id") not in results:
                    err = bool(c.get("is_error"))
                    results[c["tool_use_id"]] = {
                        "ts": ts,
                        "is_error": err,
                        "kind": error_kind(result_text(c.get("content"))) if err else None,
                    }

    waits = defaultdict(lambda: {"count": 0, "minutes": 0.0, "max_minutes": 0.0, "likely_slow_command": 0})
    questions = {"count": 0, "minutes": 0.0, "by_tool": Counter()}
    errors = defaultdict(Counter)   # kind -> label -> count
    edits = Counter()
    reverts = Counter()
    seen_old = defaultdict(set)     # file -> text replaced so far
    first_plan_order = None
    questions_before_plan = 0

    for uid, u in sorted(uses.items(), key=lambda kv: kv[1]["order"]):
        r = results.get(uid)
        gap = None
        if r and u["ts"] and r["ts"]:
            gap = (r["ts"] - u["ts"]).total_seconds() / 60
        name = u["name"]

        if name in QUESTION_TOOLS:
            questions["count"] += 1
            questions["by_tool"][name] += 1
            questions["minutes"] += gap or 0
            if first_plan_order is None and name != "ExitPlanMode":
                questions_before_plan += 1
        elif gap is not None and gap >= wait_min:
            w = waits[u["label"]]
            w["count"] += 1
            w["minutes"] += gap
            w["max_minutes"] = max(w["max_minutes"], gap)
            if u["background"] or u["timeout_s"] / 60 >= wait_min or name in LONG_RUNNING_TOOLS:
                w["likely_slow_command"] += 1

        if first_plan_order is None and (
            name in ("TaskCreate", "ExitPlanMode")
            or (name in EDIT_TOOLS and "/plans/" in (u["file"] or ""))
        ):
            first_plan_order = u["order"]

        if r and r["is_error"]:
            errors[r["kind"]][u["label"] if name == "Bash" else name] += 1

        if name in EDIT_TOOLS and u["file"] and not (r and r["is_error"]):
            f = u["file"]   # counted per full path; shortened only when printed
            edits[f] += 1
            # An edit that puts back text an earlier edit took out undoes that edit.
            if u["new"] and u["new"] in seen_old[f]:
                reverts[f] += 1
            if u["old"]:
                seen_old[f].add(u["old"])

    stalls = []
    for label, w in waits.items():
        stalls.append({"kind": "waited", "label": label, "count": w["count"],
                       "minutes": round(w["minutes"], 1), "max_minutes": round(w["max_minutes"], 1),
                       "likely_slow_command": w["likely_slow_command"]})
    if questions["count"]:
        stalls.append({"kind": "asked_person", "label": ", ".join(sorted(questions["by_tool"])),
                       "count": questions["count"], "minutes": round(questions["minutes"], 1)})
    for kind in ("refused_by_person", "hook_block", "path_denied", "tool_error"):
        for label, n in errors.get(kind, {}).items():
            stalls.append({"kind": kind, "label": label, "count": n, "minutes": 0.0})
    # Rough score: minutes waited, plus one minute for each refused or blocked call (a retry,
    # or a turn spent working around it). Command failures are ordinary work and not ranked.
    for s in stalls:
        s["score"] = round(s["minutes"] + (s["count"] if s["kind"] not in ("waited", "asked_person") else 0), 1)
    stalls.sort(key=lambda s: (-s["score"], -s["count"], s["label"]))

    return {
        "session": os.path.basename(path),
        "lines": lines,
        "tool_calls": len(uses),
        "wait_threshold_minutes": wait_min,
        "stalls": stalls,
        "errors_by_kind": {k: sum(v.values()) for k, v in sorted(errors.items())},
        "permission_modes": modes,
        "circles": {
            "files_edited_most": [{"file": rel_path(f, cwd), "edits": n, "reverts": reverts.get(f, 0)}
                                  for f, n in edits.most_common(10)],
            "edits_that_undo_an_earlier_edit": sum(reverts.values()),
            "questions_before_first_plan_or_task": questions_before_plan,
            "has_plan_or_task": first_plan_order is not None,
        },
    }


def print_text(rep, top):
    print(f"session {rep['session']}: {rep['tool_calls']} tool calls, {rep['lines']} log lines")
    print(f"\nTop stalls (score = minutes waited, +1 per refused or blocked call):")
    if not rep["stalls"]:
        print("  none")
    for s in rep["stalls"][:top]:
        extra = ""
        if s["kind"] == "waited":
            extra = f", longest {s['max_minutes']} min"
            if s["likely_slow_command"]:
                extra += f", {s['likely_slow_command']} likely a slow command, not a prompt"
        mins = f", {s['minutes']} min" if s["minutes"] else ""
        print(f"  {s['score']:>6}  {s['kind']:<18} {s['label']:<32} x{s['count']}{mins}{extra}")
    print("\nErrors by kind: " + (", ".join(f"{k} {v}" for k, v in rep["errors_by_kind"].items()) or "none"))
    print("Permission modes, in order: " + (" -> ".join(rep["permission_modes"]) or "none recorded"))
    c = rep["circles"]
    print("\nGoing-in-circles signals:")
    print(f"  questions before the first plan or task: {c['questions_before_first_plan_or_task']}"
          f" (plan or task made: {'yes' if c['has_plan_or_task'] else 'no'})")
    print(f"  edits that undo an earlier edit: {c['edits_that_undo_an_earlier_edit']}")
    for f in c["files_edited_most"][:5]:
        print(f"  {f['edits']:>4} edits  {f['file']}" + (f"  ({f['reverts']} undo)" if f["reverts"] else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--session", help="path to a session .jsonl (default: newest for this folder)")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--wait-min", type=float, default=2.0, help="minutes that count as a long wait")
    ap.add_argument("--top", type=int, default=15, help="stalls to show in text output")
    a = ap.parse_args(argv)
    path = a.session or newest_log(os.getcwd())
    if not os.path.isfile(path):
        raise SystemExit(f"session log not found: {path}")
    log("read_start", file=os.path.basename(path))
    t0 = time.time()
    rep = analyse(path, a.wait_min)
    log("read_done", lines=rep["lines"], tool_calls=rep["tool_calls"], secs=round(time.time() - t0, 2))
    if a.json:
        json.dump(rep, sys.stdout, indent=2)
        print()
    else:
        print_text(rep, a.top)


if __name__ == "__main__":
    main()
