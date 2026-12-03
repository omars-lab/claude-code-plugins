#!/usr/bin/env python3
"""Readiness check for a loop prompt, run before saying "ready to clear".

Checks the prompt file (.claude/loop/<name>.md) for what a fresh session needs, and prints one
line per problem. Exit 0 only when there are none.

  - every section: Where things are, Pages to keep true, Goal, Progress, Each run, Rules, Log
  - the pages table has URL, source and baseline columns and a claude.ai URL on every row
    (or the section says "none")
  - every top-level Goal item has a "Done when"
  - every open task key given in --tasks appears in the prompt
  - no FILL IN placeholder is left
  - it says how to start the loop (/loop), with the file's absolute path when it is in a worktree
  - the prompt is committed, and the branch is pushed, or the Log says why it is not
    ("not pushed" on a log line)

Usage:
  check_ready.py --prompt .claude/loop/<name>.md [--tasks <file, one task key per line>]
  check_ready.py --selftest
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

SECTIONS = ["where things are", "pages to keep true", "goal", "progress", "each run", "rules", "log"]


def sections(text):
    """Map lower-cased `## ` heading -> body text."""
    out, cur, buf = {}, None, []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*?)\s*$", line)
        if m:
            if cur is not None:
                out[cur] = "\n".join(buf)
            cur, buf = m.group(1).lower(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out[cur] = "\n".join(buf)
    return out


def find(secs, name):
    for k, v in secs.items():
        if k.startswith(name):
            return v
    return None


def goal_items(body):
    """Top-level numbered items: list of (title line, block text)."""
    items, cur = [], None
    for line in body.splitlines():
        m = re.match(r"^(\d+)\.\s+(.*)", line)
        if m:
            cur = [m.group(2), [line]]
            items.append(cur)
        elif cur is not None:
            cur[1].append(line)
    return [(t, "\n".join(b)) for t, b in items]


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)


def check(prompt, tasks_file=None):
    problems = []
    text = open(prompt).read()
    low = text.lower()
    secs = sections(text)

    for name in SECTIONS:
        if find(secs, name) is None and not (name == "progress" and "**progress**" in low):
            problems.append("missing section '## %s'" % name.title())

    pages = find(secs, "pages to keep true")
    if pages is not None:
        rows = [l for l in pages.splitlines() if l.strip().startswith("|")]
        if not rows:
            if "none" not in pages.lower():
                problems.append("Pages to keep true: no table and no 'none'")
        else:
            head = rows[0].lower()
            for col in ("url", "source", "baseline"):
                if col not in head:
                    problems.append("Pages table: no '%s' column" % col)
            for r in rows[2:]:
                if "claude.ai/" not in r:
                    problems.append("Pages table row has no claude.ai URL: %s" % r.strip()[:80])

    goal = find(secs, "goal")
    if goal is not None:
        items = goal_items(goal)
        if not items:
            problems.append("Goal: no numbered items")
        for title, block in items:
            if "done when" not in block.lower():
                problems.append("Goal item has no 'Done when': %s" % title[:80])

    if tasks_file:
        for key in open(tasks_file).read().splitlines():
            key = key.strip()
            if key and key.lower() not in low:
                problems.append("open task not in the prompt: %s" % key)

    if re.search(r"FILL IN", text):
        problems.append("a FILL IN placeholder is left")

    d = os.path.dirname(os.path.abspath(prompt))
    top = git(d, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        problems.append("the prompt is not in a git repo")
        return problems
    gd = git(d, "rev-parse", "--absolute-git-dir").stdout.strip()
    common = os.path.abspath(os.path.join(d, git(d, "rev-parse", "--git-common-dir").stdout.strip()))
    in_worktree = os.path.realpath(gd) != os.path.realpath(common)
    if "/loop" not in text:
        problems.append("it does not say how to start the loop (/loop ...)")
    elif in_worktree:
        absp = os.path.realpath(prompt)
        if absp not in text and os.path.abspath(prompt) not in text:
            problems.append("the prompt is in a worktree: the start line must name its absolute path %s"
                            % absp)

    rel = os.path.relpath(os.path.realpath(prompt), os.path.realpath(top.stdout.strip()))
    st = git(top.stdout.strip(), "status", "--porcelain", "--", rel).stdout.strip()
    log_body = (find(secs, "log") or "").lower()
    if st:
        problems.append("the prompt is not committed (%s)" % st.split()[0])
    up = git(d, "rev-list", "--count", "@{u}..HEAD")
    if up.returncode != 0:
        if "not pushed" not in log_body:
            problems.append("the branch has no upstream and the Log does not say why it is not pushed")
    elif up.stdout.strip() != "0" and "not pushed" not in log_body:
        problems.append("%s commit(s) not pushed and the Log does not say why" % up.stdout.strip())
    return problems


GOOD = """# Loop: sample

## Where things are
- Repo ~/work/sample-repo.

## Pages to keep true
| Page | URL | Source | Comment baseline |
|---|---|---|---|
| Guide | https://claude.ai/artifact/abc | docs/guide.html | none, 2030-01-01 |

## Goal and done-when (critical-path order)
1. **PR 7 merged.** Done when it is reviewed and merged.
2. **Fixture rebuilt.** Done when the fixture check prints 0 problems.

**Progress** is items closed out of 2.

## Each run
1. Read the state.

## Rules
- Shared state needs the owner's OK.

## How to start
`/loop %s`

## Log
- 2030-01-01: loop written. The branch is not pushed: the owner pushes it with the batch.
"""


def selftest():
    tmp = tempfile.mkdtemp(prefix="check-ready-")
    try:
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, ".claude", "loop"))
        for a in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"],
                  ["config", "user.name", "t"]):
            git(repo, *a)
        p = os.path.join(repo, ".claude", "loop", "sample.md")
        open(p, "w").write(GOOD % "sample.md")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "loop")
        tasks = os.path.join(tmp, "tasks.txt")
        open(tasks, "w").write("PR 7\nFixture rebuilt\n")
        results = []
        results.append((check(p, tasks) == [], "a complete prompt passes: %s" % check(p, tasks)))

        open(tasks, "w").write("PR 7\nRotate the key\n")
        results.append((any("Rotate the key" in x for x in check(p, tasks)), "a missing task is named"))

        bad = GOOD.replace("Done when it is reviewed and merged.", "Review it.")
        bad = bad.replace("not pushed", "written").replace("## Rules", "## Rulez")
        open(p, "w").write(bad % "sample.md")
        got = check(p)
        results.append((any("Done when" in x for x in got), "an item with no Done when is named"))
        results.append((any("Rules" in x for x in got), "a missing section is named"))
        results.append((any("not committed" in x for x in got), "an uncommitted prompt is named"))
        results.append((any("upstream" in x for x in got), "no upstream and no reason is named"))

        wt = os.path.join(tmp, "repo-wt")
        open(p, "w").write(GOOD % "sample.md")
        git(repo, "commit", "-qam", "loop")
        git(repo, "worktree", "add", "-q", "-b", "wt", wt)
        wp = os.path.join(wt, ".claude", "loop", "sample.md")
        results.append((any("absolute path" in x for x in check(wp)),
                        "a worktree prompt without its absolute path is named"))
        open(wp, "w").write(GOOD % os.path.realpath(wp))
        git(wt, "commit", "-qam", "abs path")
        results.append((check(wp) == [], "a worktree prompt with its absolute path passes: %s" % check(wp)))

        for ok, msg in results:
            print("%s %s" % ("ok  " if ok else "FAIL", msg))
        failed = [m for ok, m in results if not ok]
        print("selftest: %s" % ("%d failed" % len(failed) if failed else "%d passed" % len(results)))
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prompt")
    ap.add_argument("--tasks")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.prompt:
        ap.error("--prompt is required")
    problems = check(a.prompt, a.tasks)
    for x in problems:
        print("PROBLEM %s" % x)
    print("%d problem(s): %s" % (len(problems), "ready to clear" if not problems else "not ready"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
