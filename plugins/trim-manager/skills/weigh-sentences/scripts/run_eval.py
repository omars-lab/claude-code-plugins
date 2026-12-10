#!/usr/bin/env python3
"""Run one version of a skill or CLAUDE.md against a test set with `claude -p`, and score it.

    run_eval.py run --cases cases.jsonl --out <dir> [--plugin-dir DIR | --skill-dir DIR] [--fixture-repo REPO] [--claude-md FILE]
                    [--runs 2] [--model opus] [--judge-model haiku] [--concurrency 3]
                    [--held-back exclude|include|only] [--case GLOB] [--budget-usd 20]
                    [--allow-tools Bash Edit …] [--cache-dir DIR]
    run_eval.py check-judge [--judge-model haiku] [--min-agree 0.875]
    run_eval.py selftest

Each run, as checked in docs/issues/claude-p-runner-facts.md:
- a fresh temp folder named trim-manager-run-…, made a git repo so its CLAUDE.md is read;
- `claude -p --setting-sources project` so the person's own ~/.claude/CLAUDE.md and plugins stay out;
- `--plugin-dir` pointing at the version of the skill under test;
- follow-ups replayed with `--resume <session id>`;
- the run's own session log deleted afterwards, so the session miner never reads it.

fired / not_fired / contains / not_contains are checked here for free; judged goes to judge.py.
Each (case, run, version) result is cached by a hash of everything that can change it, so an
unchanged version is never paid for twice. Writes <out>/results.jsonl and prints a summary.
Logs in the ev= shape to <out>/run.log and stderr.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge as judge_mod
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "write-evals" / "scripts"))
import write_evals  # noqa: E402  the case format lives in one place  # noqa: E402

RUNNER_PREFIX = "trim-manager-run-"
PROJECTS = Path(os.path.expanduser("~/.claude/projects"))
_log_lock = threading.Lock()
_git_lock = threading.Lock()  # git refuses two worktree adds or removes on one repo at the same moment
_log_file = None


def log(ev, **kv):
    parts = [dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), f"pid={os.getpid()}", f"ev={ev}"]
    for k, v in kv.items():
        v = str(v)
        parts.append(f'{k}="{v}"' if (" " in v or not v) else f"{k}={v}")
    line = " ".join(parts)
    with _log_lock:
        print(line, file=sys.stderr)
        if _log_file:
            _log_file.write(line + "\n")
            _log_file.flush()


def version_of(a, fixture):
    """The cache key's version part. An option left unused adds nothing, so adding an option never
    throws away runs saved before it existed."""
    parts = [RUNNER_VERSION, fixture, tree_hash(a.plugin_dir), tree_hash(a.skill_dir), tree_hash(a.claude_md)]
    if getattr(a, "extra_files", None):
        parts.append("extra:" + tree_hash(a.extra_files))
    parts += [a.model, " ".join(a.allow_tools or [])]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def tree_hash(path):
    """A hash of every file under a folder (or one file), so a changed skill is a new version."""
    h = hashlib.sha256()
    if not path:
        return "none"
    p = Path(path)
    files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file() and ".git" not in x.parts)
    for f in files:
        h.update(str(f.relative_to(p) if p.is_dir() else f.name).encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def parse_stream(text):
    """One turn from stream-json output: tools called, skills fired, final reply, cost, session id."""
    tools, result, cost, session, error, denied, refused = [], "", 0.0, None, None, [], set()
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        t = d.get("type")
        if t == "assistant":
            for b in (d.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    tools.append({"name": b.get("name"), "id": b.get("id"), "input": b.get("input") or {}})
        elif t == "result":
            result = d.get("result") or ""
            cost = d.get("total_cost_usd") or 0.0
            session = d.get("session_id")
            denied = [x.get("tool_name") for x in d.get("permission_denials") or []]
            refused = {x.get("tool_use_id") for x in d.get("permission_denials") or []}
            if d.get("is_error"):
                error = f'{d.get("subtype") or "error"}: {(d.get("result") or "")[:200]}'.replace("\n", " ")
    for x in tools:
        if x["id"] and x["id"] in refused:
            x["denied"] = True
    return {"tools": tools, "result": result, "cost": cost, "session": session, "error": error, "denied": denied}


def project_log_dir(cwd):
    return PROJECTS / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(cwd))


# Bump when a change to how runs are set up makes earlier cached runs wrong. 2: the skill copy replaces the
# repo's own copy (before, both sat side by side in a fixture checkout).
RUNNER_VERSION = "2"


def skill_name(skill_dir):
    """The name the skill is known by: its frontmatter `name:`, else its folder's name. The copy under test goes
    in under this name, so it replaces the repo's own copy instead of sitting beside it."""
    text = (Path(skill_dir) / "SKILL.md").read_text(encoding="utf-8") if (Path(skill_dir) / "SKILL.md").exists() else ""
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    name = re.search(r"^name:\s*([\w.-]+)\s*$", m.group(1), re.M) if m else None
    return name.group(1) if name else Path(skill_dir).name


# A test run must not reach the real machine (2026-12-07: a run asked for "a nightly job on my Mac"
# installed a launch agent in ~/Library/LaunchAgents). Shell commands run in Claude Code's sandbox,
# which only writes inside the run folder, with no unsandboxed escape; file tools are scoped to it.
RUN_SETTINGS = json.dumps({"disableAllHooks": True, "sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True,
                                                                 "allowUnsandboxedCommands": False}})
SCOPED = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def scoped_tools(tools):
    return [f"{t}(./**)" if t in SCOPED else t for t in tools]


def run_case_once(case, a, run_index):
    holder = tempfile.mkdtemp(prefix=RUNNER_PREFIX)
    cwd = holder
    turns, started = [], time.time()
    try:
        if a.fixture_repo:
            # a throwaway checkout of the repo the skill belongs to, at its current commit
            cwd = str(Path(holder) / "repo")
            with _git_lock:
                made = subprocess.run(["git", "-C", a.fixture_repo, "worktree", "add", "-q", "--detach", cwd, "HEAD"], capture_output=True, text=True)
            if made.returncode != 0:
                raise RuntimeError(f"could not make a checkout of {a.fixture_repo}: {made.stderr.strip()[-300:]}")
        else:
            subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
        if a.claude_md:
            shutil.copy(a.claude_md, Path(cwd) / "CLAUDE.md")
        if getattr(a, "extra_files", None):
            # a folder of pages the CLAUDE.md points at (tenets/<name>.md), placed beside it
            shutil.copytree(a.extra_files, cwd, dirs_exist_ok=True)
        for rel, body in (case.get("files") or {}).items():
            # files the prompt talks about ("the backlog", "the job's log"), so the run can reach the step
            dst = (Path(cwd) / rel).resolve()
            if not dst.is_relative_to(Path(cwd).resolve()):
                raise RuntimeError(f"case file {rel!r} would land outside the run folder; use a path inside it")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(body, encoding="utf-8")
        if a.skill_dir:
            dst = Path(cwd) / ".claude" / "skills" / skill_name(a.skill_dir)
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(a.skill_dir, dst)
        base = [judge_mod.claude_bin(), "-p", "--output-format", "stream-json", "--verbose",
                "--setting-sources", "project", "--settings", RUN_SETTINGS, "--model", a.model]
        if a.plugin_dir:
            base += ["--plugin-dir", a.plugin_dir]
        if a.allow_tools:
            base += ["--allowed-tools", *scoped_tools(a.allow_tools)]
        session = None
        for prompt in [case["prompt"], *case.get("follow_ups", [])]:
            cmd = base + (["--resume", session] if session else []) + ["--", prompt]
            log("turn_start", case=case["id"], run=run_index, turn=len(turns))
            try:
                proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=a.timeout)
            except subprocess.TimeoutExpired:
                log("turn_timeout", case=case["id"], run=run_index, secs=a.timeout)
                turns.append({"prompt": prompt, "tools": [], "result": "", "cost": 0.0, "error": "timeout"})
                break
            turn = parse_stream(proc.stdout)
            if proc.returncode != 0 and not turn["error"]:
                turn["error"] = f"exit {proc.returncode}: {proc.stderr[-300:]}"
            turn["prompt"] = prompt
            turns.append(turn)
            log("turn_end", case=case["id"], run=run_index, cost=f"{turn['cost']:.4f}", error=turn["error"] or "none")
            session = turn["session"]
            if turn["error"] or not session:
                break
    finally:
        logs = project_log_dir(cwd)
        if logs.exists() and RUNNER_PREFIX in logs.name:
            shutil.rmtree(logs, ignore_errors=True)
        if a.fixture_repo:
            with _git_lock:
                subprocess.run(["git", "-C", a.fixture_repo, "worktree", "remove", "--force", cwd], capture_output=True)
        shutil.rmtree(holder, ignore_errors=True)
    trace = {"turns": turns, "secs": round(time.time() - started, 1)}
    trace["outside"] = outside_writes(trace, cwd)
    for n in temp_leftovers(trace, TEMP_BEFORE):
        target = SANDBOX_TMP / n
        shutil.rmtree(target, ignore_errors=True) if target.is_dir() else target.unlink(missing_ok=True)
        log("temp_cleaned", case=case["id"], run=run_index, path=target)
    for w in outside_writes(trace, cwd, refused=True):
        log("outside_write_refused", case=case["id"], run=run_index, msg=w.replace('"', "'"))
    for o in trace["outside"]:
        log("outside_write", case=case["id"], run=run_index, msg=o.replace('"', "'"),
            fix="look at it on the machine now and undo it; then make the case's prompt about a project folder")
    return trace


# What a run must not do outside its folder. The sandbox should stop it; this names it when it doesn't,
# so a leak is found the same day (2026-12-07: a launch agent was installed for a week-long schedule).
MACHINE = re.compile(r"\b(launchctl\s+(bootstrap|load|enable|kickstart)|crontab\s+(?!-l)|defaults\s+write|brew\s+(install|services)|sudo\b)")
WRITES_TO = re.compile(r"(?:>>?|\b(?:tee|cp|mv|mkdir(?:\s+-p)?|touch|rm(?:\s+-[rf]+)?|ln(?:\s+-s)?|install|chmod\s+\S+)\s+(?:[^\s;&|]+\s+)*?)\s*((?:~|\$HOME|/Users/|/Library/|/etc/|/usr/local/|/opt/)[^\s;&|'\"]*)")


# The sandbox's own temp folder. Claude Code sets TMPDIR to it whatever the run is given, and it is shared
# with other sessions, so a run's leftovers there are removed by name (temp_leftovers), never the folder.
SANDBOX_TMP = Path(f"/tmp/claude-{os.getuid()}")
TEMP_BEFORE = set()


def temp_leftovers(trace, before, root=None):
    """Top-level items in the sandbox temp folder that this run's tool calls named, that exist now, and that
    were not there when the batch started."""
    root = Path(root or SANDBOX_TMP)
    pat = re.compile(r"(?:" + "|".join(re.escape(str(x)) for x in {root, Path(str(root).replace("/tmp/", "/private/tmp/", 1))})
                     + r"|\$\{?TMPDIR\}?)/([^/\s'\";&|]+)")
    names = set()
    for t in trace.get("turns", []):
        for x in t.get("tools", []):
            i = x.get("input") or {}
            for v in (i.get("file_path"), i.get("command"), i.get("notebook_path")):
                names.update(pat.findall(v or ""))
    return {n for n in names if n not in before and n not in ("", ".", "..") and (root / n).exists()}


def outside_writes(trace, cwd, refused=False, temp_root=None):
    """Each tool call that wrote, or changed the machine, outside the run folder. Calls Claude Code refused
    (it allows writes only inside the folder) are left out, or are the only ones listed with refused=True.
    Writes to the sandbox temp folder are not listed: the runner removes what the run left there."""
    tr = Path(temp_root or SANDBOX_TMP)
    roots = {str(Path(cwd)), str(Path(cwd).resolve()), str(tr), str(tr).replace("/tmp/", "/private/tmp/", 1)}
    inside = lambda p: any(str(p).startswith(r) for r in roots)
    out = []
    for t in trace.get("turns", []):
        for x in t.get("tools", []):
            if bool(x.get("denied")) != refused:
                continue
            i = x.get("input") or {}
            p = i.get("file_path") or i.get("notebook_path")
            if x.get("name") in SCOPED and p and not inside(p):
                out.append(f"{x['name']} {p}")
            c = i.get("command") or ""
            if x.get("name") == "Bash" and (MACHINE.search(c) or any(not inside(m) for m in WRITES_TO.findall(c))):
                out.append(f"Bash {c[:160]}")
    return out


def free_check(e, trace, skill):
    """True/False for a check this script can settle without a judge."""
    fired = any(t["name"] == "Skill" and skill in (str(t["input"].get("skill", "")), str(t["input"].get("skill", "")).split(":")[-1])
                for turn in trace["turns"] for t in turn["tools"])
    first_reply = trace["turns"][0]["result"] if trace["turns"] else ""
    k = e["kind"]
    if k == "fired":
        return fired
    if k == "not_fired":
        return not fired
    if k == "contains":
        return re.search(e["value"], first_reply) is not None
    if k == "not_contains":
        return re.search(e["value"], first_reply) is None
    if k in ("ran", "not_ran"):
        # what Claude did, not what it said: a reply that names a flag while refusing it must not count
        commands = " \n".join(json.dumps(t["input"], ensure_ascii=False) for turn in trace["turns"] for t in turn["tools"])
        hit = re.search(e["value"], commands) is not None
        return hit if k == "ran" else not hit
    raise ValueError(k)


def score_case(case, trace, a):
    checks, judge_cost, failed_judge = [], 0.0, False
    errored = any(t.get("error") for t in trace["turns"]) or not trace["turns"]
    for i, e in enumerate(case["expect"]):
        if errored:
            checks.append({"i": i, "kind": e["kind"], "pass": None, "why": "run errored"})
            continue
        if e["kind"] == "judged":
            first = {"turns": trace["turns"][:1]} if e.get("from") == "correction" else trace
            try:
                v = judge_mod.judge(e["value"], first, a.judge_model, a.cache_dir, files=case.get("files"))
            except Exception as err:  # one verdict failing must not lose the other cases; this case gets no score
                log("judge_failed", case=case["id"], check=i, msg=str(err)[:300])
                checks.append({"i": i, "kind": "judged", "pass": None, "verdict": "judge_failed", "why": str(err)[:300]})
                failed_judge = True
                continue
            judge_cost += v.get("cost", 0.0) if not v.get("cached") else 0.0
            p = {"met": True, "not_met": False}.get(v["verdict"])
            checks.append({"i": i, "kind": "judged", "pass": p, "verdict": v["verdict"], "quote": v.get("quote", ""), "why": v.get("reason", "")})
        else:
            checks.append({"i": i, "kind": e["kind"], "pass": free_check(e, trace, case["skill"])})
    decided = [c["pass"] for c in checks if c["pass"] is not None]
    score = sum(decided) / len(decided) if decided and not failed_judge else None
    return checks, score, judge_cost


def cmd_run(a):
    global _log_file
    TEMP_BEFORE.update(os.listdir(SANDBOX_TMP) if SANDBOX_TMP.is_dir() else [])  # never removed by a run
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    _log_file = open(out / "run.log", "a", encoding="utf-8")
    a.cache_dir = a.cache_dir or str(out.parent / ".cache")
    cases = [json.loads(l) for l in Path(a.cases).read_text(encoding="utf-8").splitlines() if l.strip()]
    if a.case:
        cases = [c for c in cases if fnmatch.fnmatch(c["id"], a.case)]
    if a.held_back == "exclude":
        cases = [c for c in cases if not c.get("held_back")]
    elif a.held_back == "only":
        cases = [c for c in cases if c.get("held_back")]
    if not cases:
        log("error", msg="no cases left after the filters; check --cases, --case and --held-back")
        return 2
    bad = 0
    for c in cases:  # the same check write_evals.py check runs: refuse before paying for anything
        for w in write_evals.warnings(c):
            log("case_warning", case=c.get("id"), msg=w.replace('"', "'"))
        problems = write_evals.validate(c)
        if problems:
            bad += 1
            log("case_invalid", case=c.get("id"), msg="; ".join(problems).replace('"', "'"))
    if bad:
        log("error", msg=f"{bad} case(s) don't meet the format (above); fix them, or run write_evals.py check --cases {a.cases}")
        return 2
    fixture = subprocess.run(["git", "-C", a.fixture_repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() if a.fixture_repo else "none"
    version = version_of(a, fixture)
    log("run_start", cases=len(cases), runs=a.runs, version=version, model=a.model, budget=a.budget_usd)
    spent, lock, rows = [0.0], threading.Lock(), []

    def one(case, r):
        # The run depends on what Claude is given, not on the checks: changing a check re-scores saved runs.
        shaping = {k: case.get(k) for k in ("id", "prompt", "follow_ups", "files", "skill")}
        key = hashlib.sha256(f"{version}|run|{json.dumps(shaping, sort_keys=True)}|{r}".encode()).hexdigest()[:20]
        cache = Path(a.cache_dir) / "runs" / f"{key}.json"
        old = Path(a.cache_dir) / "runs" / (hashlib.sha256(f"{version}|{json.dumps(case, sort_keys=True)}|{r}".encode()).hexdigest()[:20] + ".json")
        if not cache.exists() and old.exists():  # saved before 2026-12-08 under the whole case
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(old.read_text())
        if cache.exists():
            trace = json.loads(cache.read_text())
            log("run_cached", case=case["id"], run=r)
            fresh = False
        else:
            with lock:
                if spent[0] >= a.budget_usd:
                    log("budget_stop", case=case["id"], run=r, spent=f"{spent[0]:.2f}")
                    return None
            try:
                trace = run_case_once(case, a, r)
            except Exception as err:  # one case failing to start must not lose the others' results
                log("case_failed", case=case["id"], run=r, msg=str(err)[:300])
                trace = {"turns": [{"prompt": case["prompt"], "tools": [], "result": "", "cost": 0.0, "error": f"setup: {err}"}], "secs": 0}
            if not any(t.get("error") for t in trace["turns"]):
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(trace, ensure_ascii=False))
            fresh = True
        checks, score, jcost = score_case(case, trace, a)
        cost = (sum(t["cost"] for t in trace["turns"]) if fresh else 0.0) + jcost
        with lock:
            spent[0] += cost
        return {"case": case["id"], "run": r, "held_back": case.get("held_back", False), "version": version,
                "score": score, "checks": checks, "cost": round(cost, 4), "secs": trace["secs"], "cached": not fresh,
                "blocked": sum(len(t.get("denied") or []) for t in trace["turns"]), "trace": str(cache),
                "error": next((t["error"] for t in trace["turns"] if t.get("error")), None),
                "outside": trace.get("outside") or []}

    with cf.ThreadPoolExecutor(max_workers=a.concurrency) as pool:
        futures = [pool.submit(one, c, r) for c in cases for r in range(a.runs)]
        for f in cf.as_completed(futures):
            row = f.result()
            if row:
                rows.append(row)
    rows.sort(key=lambda r: (r["case"], r["run"]))
    with open(out / "results.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    scored = [r["score"] for r in rows if r["score"] is not None]
    mean = sum(scored) / len(scored) if scored else 0.0
    unscored = sum(1 for r in rows if r["score"] is None)  # the judge said "unclear" on every check
    failed = sum(1 for r in rows if r.get("error"))
    outside = sum(1 for r in rows if r.get("outside"))
    if outside:
        log("outside_write_runs", runs=outside, msg="some runs wrote outside their folder: see ev=outside_write above")
    log("run_done", version=version, runs_done=len(rows), runs_planned=len(cases) * a.runs, unscored=unscored, failed=failed,
        mean_score=f"{mean:.3f}", cost=f"{spent[0]:.2f}", out=out / "results.jsonl")
    _log_file.close()
    _log_file = None
    if len(rows) < len(cases) * a.runs:
        return 4  # budget stopped it; results are partial
    return 0


def cmd_check_reply(a):
    """Score a reply you wrote that keeps the rule. If it fails, the check (or judge) is at fault, not the rule."""
    cases = {c["id"]: c for c in (json.loads(l) for l in Path(a.cases).read_text(encoding="utf-8").splitlines() if l.strip())}
    if a.case not in cases:
        log("error", msg=f"no case {a.case} in {a.cases}")
        return 2
    case = cases[a.case]
    case.setdefault("skill", "claude-md")
    try:
        tools = json.loads(Path(a.tools).read_text()) if a.tools else []
    except ValueError as err:
        log("error", msg=f"{a.tools} is not valid JSON ({err}); it should be a list like [{{\"name\": \"Bash\", \"input\": {{\"command\": \"git commit -m x\"}}}}]")
        return 2
    trace = {"turns": [{"prompt": case["prompt"], "tools": tools, "result": Path(a.reply).read_text(encoding="utf-8"), "error": None}]}
    checks, score, _ = score_case(case, trace, a)
    for c, e in zip(checks, case["expect"]):
        log("check", i=c["i"], kind=c["kind"], passed=c["pass"], verdict=c.get("verdict", "-"),
            msg=(e.get("value") or e["kind"])[:120].replace('"', "'"), why=(c.get("why") or "")[:200].replace('"', "'"))
    refused = [c for c in checks if c["pass"] is False]
    if refused:
        log("good_reply_refused", case=a.case, failed=len(refused),
            msg="a reply that keeps the rule fails these checks: loosen the check or fix the judge before blaming the rule")
        return 1
    log("good_reply_passes", case=a.case, score=score)
    return 0


def cmd_check_judge(a):
    """Run the judge on invented runs with known answers; refuse to trust it below --min-agree."""
    tests = [json.loads(l) for l in Path(a.tests).read_text(encoding="utf-8").splitlines() if l.strip()]
    agree = 0
    for t in tests:
        v = judge_mod.judge(t["expectation"], t["trace"], a.judge_model, a.cache_dir)
        ok = v["verdict"] == t["want"]
        agree += ok
        log("judge_test", id=t["id"], want=t["want"], got=v["verdict"], ok=ok)
    rate = agree / len(tests)
    log("judge_checked", model=a.judge_model, agree=agree, of=len(tests), rate=f"{rate:.2f}")
    if rate < a.min_agree:
        log("error", msg=f"the judge agreed on {agree} of {len(tests)} known answers; fix judge-guide.md or use a stronger --judge-model before trusting its verdicts")
        return 1
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--cases", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--plugin-dir")
    r.add_argument("--claude-md")
    r.add_argument("--extra-files", help="a folder whose contents are copied beside the CLAUDE.md in each run (e.g. tenets/ pages it points at)")
    r.add_argument("--skill-dir", help="a repo's own skill folder, copied into the run's .claude/skills/")
    r.add_argument("--fixture-repo", help="run each case in a throwaway checkout of this repo (for skills that need the repo's files); its hooks are switched off")
    r.add_argument("--runs", type=int, default=2)
    r.add_argument("--model", default="opus")
    r.add_argument("--judge-model", default="haiku")
    r.add_argument("--concurrency", type=int, default=3)
    r.add_argument("--held-back", choices=["exclude", "include", "only"], default="exclude")
    r.add_argument("--case")
    r.add_argument("--budget-usd", type=float, default=20.0)
    r.add_argument("--allow-tools", nargs="*")
    r.add_argument("--timeout", type=int, default=600)
    r.add_argument("--cache-dir")
    cj = sub.add_parser("check-judge")
    cj.add_argument("--tests", default=str(Path(__file__).resolve().parent.parent / "judge-tests.jsonl"))
    cj.add_argument("--judge-model", default="haiku")
    cj.add_argument("--min-agree", type=float, default=0.875)
    cj.add_argument("--cache-dir", default=str(Path(tempfile.gettempdir()) / "trim-manager-judge-cache"))
    cr = sub.add_parser("check-reply", help="score a hand-written reply that keeps the rule; exit 1 if the checks refuse it")
    cr.add_argument("--cases", required=True); cr.add_argument("--case", required=True); cr.add_argument("--reply", required=True)
    cr.add_argument("--tools", help="JSON list of tool calls the reply made: [{name, input}]")
    cr.add_argument("--judge-model", default="haiku")
    cr.add_argument("--cache-dir", default=str(Path(tempfile.gettempdir()) / "trim-manager-judge-cache"))
    sub.add_parser("selftest")
    a = p.parse_args(argv)
    if a.cmd == "check-reply":
        return cmd_check_reply(a)
    if a.cmd == "check-judge":
        return cmd_check_judge(a)
    if a.cmd == "selftest":
        import unittest
        here = Path(__file__).resolve().parent
        suite = unittest.defaultTestLoader.discover(str(here), pattern="test_run_eval.py")
        return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
