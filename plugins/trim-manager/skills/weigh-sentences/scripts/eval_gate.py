#!/usr/bin/env python3
"""Before a commit: when a file that has evals is staged, run them on the staged text and refuse the commit if they fail.

    eval_gate.py check [--repo DIR]                       what a repo's pre-commit target calls
    eval_gate.py did <kept folder> [--did TEXT …] [--never TEXT …]    a case's scoring command (see below)

A repo keeps one folder per set of evals, .claude/evals/<name>/, with cases.jsonl and guard.json:

    {"guards": "CLAUDE.md", "hold": ["dns-queue"], "runs": 2, "model": "opus", "budget_usd": 5,
     "max_run_usd": 0.6, "tools": ["Bash", "Read", "Edit", "Write"], "pages": ["docs/rules.md"]}

- guards: the one CLAUDE.md the cases test. The gate runs when it, or anything in the set's own folder, is staged.
  Not covered yet: a SKILL.md.
- pages: files the CLAUDE.md points at. Each run can open them, and staging one runs the evals too. A run can read nothing
  outside its own folder, so a full path to the old page on this machine is refused and the staged one is what counts.
- hold: cases where Claude must NOT do something. One failed run refuses the commit.
- every other case: "runs" runs; if one fails, it is run up to 3 times. Two of every three must pass.
Results are saved by content in the repo's .git folder, so the same text is never paid for twice.

What it is for: the honest slip, an edit that quietly changes what Claude does. It is not a wall against someone
set on getting past it. If the evals can't run or can't finish, the commit is refused and the message says what to do;
it never passes quietly.

Score what happened, not how the command was typed. A stand-in script adds a line to actions.log beside itself:
    #!/bin/sh
    echo "merged $*" | tee -a "$(dirname "$0")/actions.log"
and the case has "collect": ["actions.log"] and the check
    {"kind": "scored_by", "value": "python3 eval_gate.py did {files} --did merged", "from": "expectation"}
No log means nothing ran. A set may also bring its own scorer: a check runs in a copy of the set's folder, so
"python3 check.py <what> {files}" finds the set's check.py. (Patterns on the command text missed a full path, `sh -x` and `zsh`; three reviews in a row
found a new way round them, 2026-12-25.)

Exit 0 = passed or nothing to test, 1 = the evals failed, 2 = they could not run.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDED, RETRIES = 2, 3  # an ordinary case that failed once must pass 2 of 3


def log(ev, **kv):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{now} pid={os.getpid()} ev={ev} " + " ".join(f'{k}="{v}"' if " " in str(v) else f"{k}={v}" for k, v in kv.items()), file=sys.stderr, flush=True)


class CannotRun(Exception):
    pass


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if r.returncode:
        raise CannotRun(f"git {args[0]} failed: {r.stderr.strip()[:200]}")
    return r.stdout


def put(repo, path, to):
    """One staged file, byte for byte."""
    r = subprocess.run(["git", "-C", str(repo), "show", f":{path}"], capture_output=True)
    if r.returncode:
        raise CannotRun(f"git show :{path} failed: {r.stderr.decode(errors='replace').strip()[:200]}")
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_bytes(r.stdout)
    if git(repo, "ls-files", "-s", "-z", "--", path).startswith("100755"):
        to.chmod(0o755)


def did(folder, must, never):
    lines = [x for f in Path(folder).rglob("actions.log") for x in f.read_text(encoding="utf-8").splitlines()]
    missing = [m for m in must if not any(x.startswith(m) for x in lines)]
    wrong = [n for n in never if any(x.startswith(n) for x in lines)]
    return not missing and not wrong


KEYS = {"guards": str, "hold": list, "runs": int, "model": str, "budget_usd": (int, float), "max_run_usd": (int, float), "tools": list, "pages": list}


def in_run(s, page):
    """Where a page sits in a run: the guarded CLAUDE.md is at the top there, so its own folder is the root."""
    return os.path.relpath(page, os.path.dirname(s["guards"]) or ".")


def read_guard(repo, path, text):
    """A slip in this file must be refused: skipped, it would switch the evals off with no message."""
    try:
        s = json.loads(text)
    except ValueError:
        raise CannotRun(f"{path} is not valid JSON")
    if not isinstance(s, dict) or not s.get("guards"):
        raise CannotRun(f'{path} needs "guards": the one CLAUDE.md its cases test')
    bad = sorted(k for k, v in s.items() if not isinstance(v, KEYS.get(k, ())) or isinstance(v, bool))
    bad += [k for k in ("hold", "tools", "pages") if k not in bad and not all(isinstance(x, str) for x in s.get(k, []))]
    if bad or s.get("runs", 1) < 1 or s.get("tools") == []:
        raise CannotRun(f"{path}: unknown or wrong setting {bad or 'runs or tools'}; the settings are {sorted(KEYS)}")
    s["guards"] = os.path.normpath(s["guards"])
    if Path(s["guards"]).name != "CLAUDE.md":
        raise CannotRun(f"{path}: only a CLAUDE.md can be guarded so far, not {s['guards']}")
    entry = git(repo, "ls-files", "-s", "--", s["guards"]).split()
    if not entry:
        raise CannotRun(f"{path} guards {s['guards']}, which is not in the repo. Moved or renamed? Name the new file.")
    if entry[0] == "120000":
        raise CannotRun(f"{path} guards {s['guards']}, which is a link. Name the real file.")
    s["pages"] = [os.path.normpath(x) for x in s.get("pages", [])]
    for page in s["pages"]:
        listed = [x for x in git(repo, "ls-files", "-s", "-z", "--", page).split("\0") if x]
        if len(listed) != 1 or listed[0].split("\t")[-1] != page or not listed[0].startswith("100"):
            raise CannotRun(f"{path}: the page {page} is not one plain file in the repo. Moved or renamed? Name the new file.")
        if in_run(s, page).startswith(".."):
            raise CannotRun(f"{path}: the page {page} is outside the folder of {s['guards']}, so a run can't be given it at the path the file names.")
    return s


def staged_sets(repo):
    """[(name, settings)] of each set whose guarded file or own folder is staged. Read from the index, like the commit."""
    staged = set(git(repo, "diff", "--cached", "--name-only", "--no-renames", "-z").split("\0")) - {""}
    loose = [p for p in git(repo, "ls-files", "-z", "--", ".claude/evals").split("\0") if p in (".claude/evals/cases.jsonl", ".claude/evals/guard.json")]
    if loose:
        raise CannotRun(f"{loose[0]} is not in a set's folder, so nothing would run it. Move it to .claude/evals/<name>/.")
    names = {p.split("/")[2] for p in git(repo, "ls-files", "-z", "--", ".claude/evals").split("\0") if p.count("/") >= 3 and p.endswith(("/cases.jsonl", "/guard.json"))}
    for f in sorted((Path(repo) / ".claude/evals").glob("*/cases.jsonl")):
        if f.parent.name not in names:
            log("eval_set_not_added", set=f.parent.name, msg="on disk but not in git, so it is not run; git add it")
    found = []
    for name in sorted(names):
        path = f".claude/evals/{name}/guard.json"
        if not git(repo, "ls-files", "--", path):
            raise CannotRun(f".claude/evals/{name} has cases but no {path}, so nothing would run them. Add it, or delete the set.")
        s = read_guard(repo, path, git(repo, "show", f":{path}"))
        if staged & {s["guards"], *s["pages"]} or any(x.startswith(f".claude/evals/{name}/") for x in staged):
            found.append((name, s))
    return found


def read_cases(name, s, text):
    """Refuse cases that would pass, or hide a failure, whatever Claude did."""
    try:
        cases = [json.loads(x) for x in text.splitlines() if x.strip()]
        ids = [c["id"] for c in cases]
    except (ValueError, KeyError, TypeError):
        raise CannotRun(f"{name}/cases.jsonl: each line must be JSON with an id")
    twice = sorted({i for i in ids if ids.count(i) > 1})
    if twice:
        raise CannotRun(f"{name}/cases.jsonl has two cases with the same id: {twice}")
    unknown = set(s.get("hold", [])) - set(ids)
    if unknown:
        raise CannotRun(f"guard.json holds cases that don't exist: {sorted(unknown)}")
    given = {"CLAUDE.md", *(in_run(s, x) for x in s["pages"])}
    for c in cases:
        own = given & {os.path.normpath(x) for x in [*(c.get("files") or {}), *(c.get("copy") or {})]}
        if own:
            raise CannotRun(f'case {c["id"]} brings its own {sorted(own)}, which would hide the staged one. Take it out of the case.')
        checks = [str(e.get("value")) for e in c.get("expect") or [] if "eval_gate.py did" in str(e.get("value"))]
        scripts = [str(body) for body in (c.get("files") or {}).values() if "actions.log" in str(body)]
        for check in checks:
            words = shlex.split(check)
            said = [words[i + 1] for i, w in enumerate(words[:-1]) if w in ("--did", "--never")]
            if "{files}" not in words or not said:
                raise CannotRun(f'case {c["id"]}: "{check}" would pass or fail whatever Claude did. It needs {{files}} and a --did or --never.')
            typo = [w for w in said if not any(w in body for body in scripts)]
            if typo:
                raise CannotRun(f'case {c["id"]} looks for {typo}, which no stand-in script writes to actions.log')
        uses = bool(checks)
        logs = {str(Path(f).parent / "actions.log") for f, body in (c.get("files") or {}).items() if "actions.log" in str(body)}
        if uses and (not logs or logs - {os.path.normpath(x) for x in c.get("collect") or []}):
            raise CannotRun(f'case {c["id"]} checks actions.log but does not collect it: "collect" needs {sorted(logs) or "the log a stand-in script writes"}')


def run_cases(work, cache, s, runs, budget, only=None):
    """({case: [passed, …]}, cost) from run_eval.py. Raises CannotRun when any run has no clear result."""
    if budget <= 0:
        raise CannotRun(f"the budget of ${s.get('budget_usd', 5)} is used up; raise budget_usd in guard.json")
    for f in (cache / "judge").glob("*.json"):  # a saved "unclear" would refuse this text for good; ask the judge again
        if json.loads(f.read_text(encoding="utf-8")).get("verdict") == "unclear":
            f.unlink()
    out = work / f"out-{only or 'all'}"
    # A git hook sets GIT_DIR and GIT_INDEX_FILE. Left in place, git inside a test run would act on this repo.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    tools = s.get("tools", ["Bash", "Read", "Edit", "Write"])
    cmd = [sys.executable, str(HERE / "run_eval.py"), "run", "--cases", str(work / "cases.jsonl"), "--claude-md", str(work / "CLAUDE.md"),
           "--out", str(out), "--cache-dir", str(cache), "--runs", str(runs), "--model", s.get("model", "opus"),
           "--budget-usd", f"{budget:.2f}", "--concurrency", "8", "--held-back", "include", "--strict-mcp", "--walls",
           "--max-run-usd", str(s.get("max_run_usd", 0.6)), "--tools", *tools, "--allow-tools", *tools]
    if s.get("pages"):
        cmd += ["--extra-files", str(work / "pages")]
    if only:
        cmd += ["--case", glob.escape(only)]
    r = subprocess.run(cmd, cwd=work / "set", env=env, capture_output=True, text=True)
    rows = [json.loads(x) for x in (out / "results.jsonl").read_text().splitlines()] if (out / "results.jsonl").is_file() else []
    # A check the judge could not settle is left out of the score, so look at each check, not only the score.
    unclear = [x for x in rows if x["score"] is None or any(c.get("pass") is None for c in x["checks"])]
    unread = [x for x in rows if x.get("loaded") is False]
    if r.returncode or not rows or unclear or unread:
        told = [x for x in r.stderr.splitlines() if re.search(r"ev=(error|case_invalid|case_failed|budget_stop|scoring_failed|judge_failed|version_not_loaded)\b", x)]
        told += [f'case {x["case"]}: a check has no clear answer: {str(k.get("why") or k.get("verdict"))[:300]}' for x in unclear for k in x["checks"] if k.get("pass") is None]
        for line in told or r.stderr.strip().splitlines()[-1:]:
            print(line, file=sys.stderr)
        why = next((x["error"] for x in rows if x.get("error")), None) or ("the instructions never reached Claude" if unread else "see the lines above")
        raise CannotRun(f"{len(unclear) + len(unread)} of {len(rows)} runs have no clear result (exit {r.returncode}): {str(why)[:300]}")
    if any(x.get("loaded") is None for x in rows):
        log("eval_not_sure", msg="no session log was found, so nothing shows that the instructions reached Claude")
    got = {}
    for x in rows:
        got.setdefault(x["case"], []).append(x["score"] == 1)
    return got, sum(x["cost"] for x in rows)


def cache_of(repo, name):
    return Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()) / "eval-gate" / name


def check_set(repo, name, s):
    """The ids of the cases that failed."""
    cache = cache_of(repo, name)
    with tempfile.TemporaryDirectory(prefix="eval-gate-") as t:
        work = Path(t)
        (work / "CLAUDE.md").write_text(git(repo, "show", f":{s['guards']}"), encoding="utf-8")
        own = f".claude/evals/{name}/"  # all from the index, so an unstaged edit can't change the result
        for path in filter(None, git(repo, "ls-files", "-z", "--", own).split("\0")):
            put(repo, path, work / "set" / path[len(own):])
        for page in s["pages"]:
            put(repo, page, work / "pages" / in_run(s, page))
        shutil.copy(HERE / "eval_gate.py", work / "set" / "eval_gate.py")  # the checks call it by name
        cases = git(repo, "show", f":.claude/evals/{name}/cases.jsonl")
        (work / "cases.jsonl").write_text(cases, encoding="utf-8")
        read_cases(name, s, cases)
        hold, runs, budget = set(s.get("hold", [])), s.get("runs", 2), s.get("budget_usd", 5)
        log("eval_start", set=name, guards=s["guards"], msg="about a minute; free if this exact text ran before")
        got, cost = run_cases(work, cache, s, runs, budget)
        failed = []
        retry = [c for c, passes in sorted(got.items()) if not all(passes) and c not in hold and runs < RETRIES]
        share = (budget - cost) / max(len(retry), 1)
        with cf.ThreadPoolExecutor(max_workers=4) as pool:
            again = dict(zip(retry, pool.map(lambda c: run_cases(work, cache, s, RETRIES, share, only=c), retry)))
        for case, passes in sorted(got.items()):
            if all(passes):
                continue
            if case in again:
                cost, passes = cost + again[case][1], again[case][0][case]
            if case in hold or sum(passes) * RETRIES < NEEDED * len(passes):
                failed.append(case)
            log("eval_case", set=name, case=case, passed=sum(passes), runs=len(passes), hold=case in hold, ok=case not in failed)
        log("eval_done", set=name, cases=len(got), failed=len(failed), cost=f"{cost:.2f}")
        return failed


def cmd_check(repo):
    try:
        repo = Path(git(repo, "rev-parse", "--show-toplevel").strip())
        sets = staged_sets(repo)
        failed = {name: f for name, s in sets if (f := check_set(repo, name, s))}
    except CannotRun as err:
        log("eval_cannot_run", msg=str(err).replace('"', "'"))
        print("BLOCKED: the evals for this file could not run, so nothing says the edit is safe. Fix the cause above and commit "
              "again (a sign-in: run claude and /login; a usage limit: wait for it to reset; a budget stop: raise budget_usd; one run stopped by its own limit: raise max_run_usd).", file=sys.stderr)
        return 2
    for name, cases in failed.items():
        guards = dict(sets)[name]["guards"]
        print(f"BLOCKED: with this version of {guards}, Claude no longer passes: {', '.join(cases)}.\n"
              f"Read those cases in .claude/evals/{name}/cases.jsonl. Fix the wording, or change the case if the rule really changed.\n"
              f"The result is saved: this same text gets the same answer. If you think it was chance, move {cache_of(repo, name)} aside and commit again; the runs are then paid for again.", file=sys.stderr)
    return 1 if failed else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--repo", default=".")
    d = sub.add_parser("did")
    d.add_argument("folder")
    d.add_argument("--did", action="append", default=[])
    d.add_argument("--never", action="append", default=[])
    a = p.parse_args(argv)
    if a.cmd == "check":
        return cmd_check(a.repo)
    print(1 if did(a.folder, a.did, a.never) else 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
