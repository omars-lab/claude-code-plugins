#!/usr/bin/env python3
"""Run the same task under several versions of a hook and measure what each changed.

The hook counterpart of `weigh-sentences/scripts/run_eval.py`, which tests CLAUDE.md lines. Each case is a
small seeded repo, a prompt that does not mention what the hook is about, and a check command that exits 0
when the job the hook exists for got done (the doc was updated, the test was added). Each arm is a folder laid
over the seed: its `.claude/settings.json` holds the hook, its `.claude/hooks/` the script. An arm named
`none` adds nothing, which shows what Claude does untold.

For every run it records:
  passed   the case's check exited 0 after the session
  fired    the hook ran at least once (a hook message in the session's log)
  reached  the hook's message reached Claude: a blocking result, or Claude acted after it before ending
  cost     the session's cost in dollars, from Claude Code's own result line

  python3 run_hook_ab.py run --cases <cases.json> --arm none --arm current=<dir> --arm candidate=<dir>
                             [--runs 5] [--model <id>] [--effort <level>] [--budget-usd 20] [--timeout 600] --out <dir>
  python3 run_hook_ab.py summary --out <dir>

Rows go to <out>/runs.jsonl, one per run, and are reused on a rerun (only missing runs cost). Logs are
`ev=` lines on stderr.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROJECTS = Path.home() / ".claude" / "projects"
RUNNER_PREFIX = "hookab-"
# Shell commands run in Claude Code's sandbox, which writes only inside the run folder. Hooks are left on:
# they are what is being tested. They are the arm's own scripts, run by Claude Code itself.
RUN_SETTINGS = json.dumps({"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False}})
TOOLS = ["Read", "Edit", "Write", "Bash", "Grep", "Glob"]


def log(ev, **kv):
    # Quoted outside the f-string: a backslash inside one is a syntax error before Python 3.12.
    shown = {k: json.dumps(v) if isinstance(v, str) and re.search(r"\s", v) else v for k, v in kv.items()}
    parts = " ".join(f"{k}={v}" for k, v in shown.items())
    print(f"{datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')} pid={os.getpid()} ev={ev} {parts}",
          file=sys.stderr, flush=True)


def claude_bin():
    return shutil.which("claude") or str(Path.home() / ".claude" / "local" / "claude")


def parse_arm(spec):
    """`none`, or `<name>=<folder>`."""
    if spec == "none":
        return "none", None
    name, _, folder = spec.partition("=")
    if not name or not folder:
        raise SystemExit(f"--arm {spec!r}: use none or <name>=<folder>")
    if not (Path(folder) / ".claude" / "settings.json").exists():
        raise SystemExit(f"--arm {spec!r}: {folder}/.claude/settings.json not found; an arm folder holds the hook's settings")
    return name, folder


def load_cases(path):
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(cases, dict):
        cases = cases.get("cases", [])
    for c in cases:
        for k in ("id", "prompt", "check"):
            if not c.get(k):
                raise SystemExit(f"case {c.get('id', '?')!r} has no {k!r}")
        if re.search(r"\bdocs?\b|README|document", c["prompt"], re.I) and not c.get("prompt_may_name_the_job"):
            log("warn_prompt_names_job", case=c["id"], msg="the prompt asks for what the hook is about, so every arm may pass")
    return cases


def seed(cwd, case, arm_dir):
    for rel, body in (case.get("files") or {}).items():
        dst = (Path(cwd) / rel).resolve()
        if not dst.is_relative_to(Path(cwd).resolve()):
            raise SystemExit(f"case file {rel!r} would land outside the run folder")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(body, encoding="utf-8")
    # A committed seed, so hooks that read `git diff` see only what the session changed.
    subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
    subprocess.run(["git", "add", "-A"], cwd=cwd, check=True)
    subprocess.run(["git", "-c", "user.name=seed", "-c", "user.email=seed@example.invalid", "commit", "-qm", "seed"], cwd=cwd, check=True)
    if arm_dir:
        shutil.copytree(arm_dir, cwd, dirs_exist_ok=True)
        for f in (Path(cwd) / ".claude" / "hooks").glob("*"):
            f.chmod(0o755)


def parse_stream(text):
    cost, session, error = 0.0, None, None
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "result":
            cost = d.get("total_cost_usd") or 0.0
            session = d.get("session_id")
            if d.get("is_error"):
                error = f'{d.get("subtype") or "error"}: {(d.get("result") or "")[:200]}'.replace("\n", " ")
    return cost, session, error


def hook_signals(records):
    """fired: any hook message in the log. reached: a blocking hook result (Claude Code hands it to Claude),
    or Claude made a tool call after a hook message (it kept working instead of ending)."""
    fired = reached = False
    kinds = {}
    seen_hook = False
    for r in records:
        a = r.get("attachment") or {}
        t = a.get("type") or ""
        if r.get("type") == "attachment" and t.startswith("hook_") and a.get("hookEvent"):
            # Every session logs hook attachments for its own built-in events too; count only ones with output.
            body = a.get("content") or a.get("stdout") or a.get("stderr") or a.get("blockingError") or ""
            if not body:
                continue
            fired = seen_hook = True
            kinds[f'{a.get("hookEvent")}:{t}'] = kinds.get(f'{a.get("hookEvent")}:{t}', 0) + 1
            if t == "hook_blocking_error":
                reached = True
        elif seen_hook and r.get("type") == "assistant":
            if any(isinstance(b, dict) and b.get("type") == "tool_use" for b in (r.get("message") or {}).get("content") or []):
                reached = True
    return fired, reached, kinds


def read_log(cwd, session):
    d = PROJECTS / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(cwd))
    f = d / f"{session}.jsonl"
    recs = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                recs.append(json.loads(line))
            except ValueError:
                pass
    return recs, d


def models_used(text):
    """The models that really answered, by Claude Code's own count: a short name or a setting can point elsewhere."""
    for line in reversed(text.splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") == "result":
            return sorted(d.get("modelUsage") or {})
    return []


def changes(cwd):
    """What the session changed, hook files left out, so a person or a judge can read it later."""
    subprocess.run(["git", "add", "-A", "-N", "."], cwd=cwd, capture_output=True, check=True)
    return subprocess.run(["git", "diff", "HEAD", "--", ".", ":!.claude", ":(exclude,glob)**/__pycache__/**"], cwd=cwd, capture_output=True, text=True, check=True).stdout


def one_run(case, arm, arm_dir, idx, a):
    holder = tempfile.mkdtemp(prefix=RUNNER_PREFIX)
    cwd = os.path.join(holder, "repo")
    os.mkdir(cwd)
    started = time.time()
    row = {"case": case["id"], "arm": arm, "run": idx}
    logs = None
    try:
        seed(cwd, case, arm_dir)
        cmd = [claude_bin(), "-p", "--output-format", "stream-json", "--verbose", "--setting-sources", "project",
               "--settings", RUN_SETTINGS, "--model", a.model, *(["--effort", a.effort] if a.effort else []), "--allowed-tools", *TOOLS, "--", case["prompt"]]
        log("run_start", case=case["id"], arm=arm, run=idx)
        try:
            proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=a.timeout)
            cost, session, error = parse_stream(proc.stdout)
            row["models"] = models_used(proc.stdout)
            if proc.returncode and not error:
                error = f"exit {proc.returncode}: {proc.stderr[-200:]}"
        except subprocess.TimeoutExpired:
            log("run_timeout", case=case["id"], arm=arm, run=idx, secs=a.timeout)
            cost, session, error = 0.0, None, "timeout"
        check = subprocess.run(case["check"], cwd=cwd, shell=True, capture_output=True, text=True, timeout=60)
        recs, logs = read_log(cwd, session) if session else ([], None)
        fired, reached, kinds = hook_signals(recs)
        row.update(passed=check.returncode == 0, fired=fired, reached=reached, hook_kinds=kinds,
                   changes=changes(cwd), model=a.model, effort=a.effort, cost=round(cost, 4), secs=round(time.time() - started, 1), error=error)
    finally:
        if logs and logs.exists() and RUNNER_PREFIX in logs.name:
            shutil.rmtree(logs, ignore_errors=True)
        shutil.rmtree(holder, ignore_errors=True)
    log("run_done", case=case["id"], arm=arm, run=idx, passed=row.get("passed"), fired=row.get("fired"),
        reached=row.get("reached"), cost=row.get("cost"), error=row.get("error") or "none")
    return row


def load_rows(out):
    f = Path(out) / "runs.jsonl"
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()] if f.exists() else []


def cmd_run(a):
    cases = load_cases(a.cases)
    arms = [parse_arm(s) for s in a.arm]
    if len({n for n, _ in arms}) != len(arms):
        raise SystemExit("two arms share a name")
    Path(a.out).mkdir(parents=True, exist_ok=True)
    done = {(r["case"], r["arm"], r["run"]) for r in load_rows(a.out) if not r.get("error")}
    spent = 0.0
    # Interleave arms run by run, so a budget stop leaves the arms even rather than one arm finished.
    for idx in range(a.runs):
        for case in cases:
            for name, folder in arms:
                if (case["id"], name, idx) in done:
                    continue
                if spent >= a.budget_usd:
                    log("budget_stop", spent=round(spent, 2), cap=a.budget_usd, msg="rerun with a higher --budget-usd; finished runs are reused")
                    return 4
                row = one_run(case, name, folder, idx, a)
                spent += row.get("cost") or 0
                with open(Path(a.out) / "runs.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row) + "\n")
    log("all_done", spent=round(spent, 2))
    return cmd_summary(a)


def summarize(rows):
    """Latest good row per (case, arm, run), then rates per case and arm."""
    latest = {}
    for r in rows:
        if not r.get("error"):
            latest[(r["case"], r["arm"], r["run"])] = r
    table = {}
    for (case, arm, _), r in latest.items():
        t = table.setdefault(case, {}).setdefault(arm, {"runs": 0, "passed": 0, "fired": 0, "reached": 0, "cost": 0.0})
        t["runs"] += 1
        for k in ("passed", "fired", "reached"):
            t[k] += 1 if r.get(k) else 0
        t["cost"] += r.get("cost") or 0
    return table


def cmd_summary(a):
    table = summarize(load_rows(a.out))
    lines = ["| case | arm | runs | passed | hook fired | reached Claude | cost |", "|---|---|---|---|---|---|---|"]
    for case, arms in table.items():
        for arm, t in arms.items():
            n = t["runs"] or 1
            lines.append(f'| {case} | {arm} | {t["runs"]} | {t["passed"]/n:.2f} | {t["fired"]/n:.2f} | {t["reached"]/n:.2f} | ${t["cost"]:.2f} |')
    runs = {(c, arm): t["runs"] for c, arms in table.items() for arm, t in arms.items()}
    if len(set(runs.values())) > 1:
        lines.append("\nUneven: arms ran different numbers of runs, so their rates can't be compared yet. Rerun to fill the gaps.")
    text = "\n".join(lines)
    (Path(a.out) / "summary.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--cases", required=True)
    r.add_argument("--arm", action="append", required=True)
    r.add_argument("--runs", type=int, default=5)
    r.add_argument("--model", default="opus")
    r.add_argument("--effort", default=None)
    r.add_argument("--budget-usd", type=float, default=20.0)
    r.add_argument("--timeout", type=int, default=600)
    r.add_argument("--out", required=True)
    s = sub.add_parser("summary")
    s.add_argument("--out", required=True)
    a = p.parse_args(argv)
    return cmd_run(a) if a.cmd == "run" else cmd_summary(a)


if __name__ == "__main__":
    sys.exit(main())
