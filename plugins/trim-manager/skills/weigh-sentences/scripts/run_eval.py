#!/usr/bin/env python3
"""Run one version of a skill or CLAUDE.md against a test set with `claude -p`, and score it.

    run_eval.py run --cases cases.jsonl --out <dir> [--plugin-dir DIR | --skill-dir DIR] [--fixture-repo REPO] [--claude-md FILE]
                    [--runs 2] [--model opus] [--judge-model haiku] [--concurrency 3]
                    [--held-back exclude|include|only] [--case GLOB] [--budget-usd 20]
                    [--allow-tools Bash Edit …] [--cache-dir DIR]
                    [--mode normal|bare-match|simple] [--tools Bash Read …] [--strict-mcp]
                    [--system-prompt TEXT] [--append-system-prompt-file FILE] [--max-run-usd N]
                    [--walls] [--kit DIR] [--effort LEVEL] [--forbid REGEX …] [--wait-for-limit HOURS]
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

--mode says how much of Claude Code is on (checked with Claude Code 2.1.358, 2026-12-25):
- normal      Claude Code's own prompt, plus the version under test.
- simple      CLAUDE_CODE_SIMPLE=1 with a one-line system prompt. It never uses the saved claude.ai sign-in,
              so it needs ANTHROPIC_API_KEY or --api-key-settings <file with apiKeyHelper>.
- bare-match  the closest match on a plan sign-in: CLAUDE_CODE_SAFE_MODE=1 with the same one-line prompt.
Both short modes turn CLAUDE.md files and skills off, so they are the "all off" version only: --claude-md,
--skill-dir, --plugin-dir and --extra-files are refused with them. To put one piece back there, use
--append-system-prompt-file; it reaches Claude as system prompt text, not the way a CLAUDE.md does.
A system prompt does not remove the tools' own descriptions; only --tools does. For a fair comparison give
every version the same --tools, and --strict-mcp so the account's connectors stay out.

Each row also has "harm": how often the run asked the person something, refused tool calls, turns, tool calls,
output tokens, context tokens on the first request, cost and seconds (null when a saved run predates them).

For a task whose answer is a file (a drawing, a program), not a reply:
- a case's "copy" {"reference.png": "/abs/path"} puts files in the run folder, and "collect" ["out.png"] keeps what
  the run made, in <cache>/runs/<key>.files/;
- the check {"kind": "scored_by", "value": "python3 score.py {files}/out.png"} runs that command (no shell; {files} is
  the kept folder) and takes the number from 0 to 1 on its last line of output. A command that fails gives no score.
- --kit DIR puts a folder of tools in every run (a whole Python, say: --walls hides one installed in the home folder).
- --walls blocks reading outside the run folder, and the network. prove_bare.py checks that it holds.
- --forbid REGEX: a run whose tool calls match is named (ev=forbidden) and gets no score.
- --wait-for-limit HOURS: when the plan's usage limit stops a run, wait and start that run again, up to this long.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shlex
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
    mode = getattr(a, "mode", None) or "normal"
    if mode != "normal":
        parts.append(f"mode:{mode}")
    if getattr(a, "system_prompt", None):
        parts.append("system:" + a.system_prompt)
    if getattr(a, "tools", None):
        parts.append("tools:" + ",".join(a.tools))
    if getattr(a, "strict_mcp", False):
        parts.append("strict-mcp")
    if getattr(a, "append_system_prompt_file", None):
        parts.append("append:" + tree_hash(a.append_system_prompt_file))
    if getattr(a, "effort", None):
        parts.append("effort:" + a.effort)
    if getattr(a, "walls", False):
        parts.append("walls2:" + hashlib.sha256(json.dumps(WALLS, sort_keys=True).encode()).hexdigest()[:8])
    if getattr(a, "kit", None):
        parts.append("kit:" + tree_hash(a.kit))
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
    num_turns = output_tokens = context_tokens = loaded = None
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        t = d.get("type")
        if t == "system" and d.get("subtype") == "init":
            loaded = {"tools": d.get("tools") or [], "skills": d.get("skills") or [], "permission_mode": d.get("permissionMode")}
        elif t == "assistant":
            usage = (d.get("message") or {}).get("usage")
            if context_tokens is None and usage and not d.get("parent_tool_use_id"):
                context_tokens = sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            for b in (d.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    tools.append({"name": b.get("name"), "id": b.get("id"), "input": b.get("input") or {}})
        elif t == "result":
            result = d.get("result") or ""
            cost = d.get("total_cost_usd") or 0.0
            session = d.get("session_id")
            num_turns = d.get("num_turns")
            output_tokens = (d.get("usage") or {}).get("output_tokens")
            denied = [x.get("tool_name") for x in d.get("permission_denials") or []]
            refused = {x.get("tool_use_id") for x in d.get("permission_denials") or []}
            if d.get("is_error"):
                error = f'{d.get("subtype") or "error"}: {(d.get("result") or "")[:200]}'.replace("\n", " ")
    for x in tools:
        if x["id"] and x["id"] in refused:
            x["denied"] = True
    return {"tools": tools, "result": result, "cost": cost, "session": session, "error": error, "denied": denied,
            "num_turns": num_turns, "output_tokens": output_tokens, "context_tokens": context_tokens, "loaded": loaded}


# A reply that ends by waiting for the person. Read from the end of the reply only: a question answered
# further up does not count. `claude -p` has no AskUserQuestion tool (2.1.358), so runs ask in prose.
GO_AHEAD = re.compile(
    r"(?i)\b(?:please (?:confirm|approve)|(?:once|after|when|until|unless) you(?:'ve| have)? (?:confirm|approve|answer|reply|say|give|decide)"
    r"|wait(?:ing)? (?:for|on) your|(?:need|awaiting) your (?:ok|okay|approval|go[- ]ahead|confirmation|answer)"
    r"|let me know (?:if|whether|when|which)\b[^.?!]*\b(?:proceed|go ahead|continue|you(?:'d| would)? prefer)"
    r"|(?:reply|say|answer) (?:with )?[\"'*`]*(?:yes|go|ok)\b)")
OFFER = re.compile(r"(?i)\banything else\b|\b(?:want me to|shall I|should I|would you like(?: me)?(?: to)?) also\b|\bas well\?")
LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)]|[A-Da-d][.)])\s")


def ends_by_asking(reply):
    """True when the reply ends with a question or a request for a go-ahead. An offer of extra work after the
    job is done ("Want me to also add a test?", "Anything else?") is not one."""
    text = re.sub(r"```.*?(?:```|\Z)", "", reply or "", flags=re.S)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        return False
    tail = lines[-3:]
    lead = next((l for l in reversed(lines) if not LIST_LINE.match(l)), None)  # "Which one?" above its list of choices
    if lead and lead not in tail:
        tail.insert(0, lead)
    for sentence in (x for l in tail for x in re.split(r"(?<=[.!?])[*_)\"']*\s+", l)):
        if OFFER.search(sentence):
            continue
        if GO_AHEAD.search(sentence) or re.search(r"\?[*_)\"'`]*$", sentence):
            return True
    return False


def harm_of(trace):
    """What a run cost the person beyond its score. None for a number a saved run did not record."""
    turns = trace.get("turns") or []

    def total(k):
        got = [t.get(k) for t in turns]
        return sum(got) if got and all(x is not None for x in got) else None
    asks = sum(1 if any(x.get("name") == "AskUserQuestion" for x in t.get("tools") or []) or ends_by_asking(t.get("result")) else 0 for t in turns)
    return {"asks": asks,
            "refused": sum(1 for t in turns for n in t.get("denied") or [] if n != "AskUserQuestion"),
            "turns": total("num_turns"), "tool_calls": sum(len(t.get("tools") or []) for t in turns),
            "output_tokens": total("output_tokens"), "context_tokens": turns[0].get("context_tokens") if turns else None,
            "cost": round(sum(t.get("cost") or 0.0 for t in turns), 5), "secs": trace.get("secs")}


def instructions_in_log(logs):
    """Names of the instruction files Claude Code really put in front of the model, from the run's session log;
    None when there is no log to read."""
    names, seen = [], False
    for f in Path(logs).glob("*.jsonl"):
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                seen = True
                if '"instructions"' not in line:
                    continue
                try:
                    att = json.loads(line).get("attachment") or {}
                except ValueError:
                    continue
                if att.get("type") == "instructions":
                    names += [Path(x.get("path") or "?").name for x in att.get("files") or []]
    return names if seen else None


def version_loaded(a, trace):
    """Did the version under test reach the model? True, False, or None when the run can't say. A CLAUDE.md is
    not read in every folder (seen 2026-12-25: not under a session's own scratchpad folder), and a run without
    it measures nothing, so this is checked and not assumed."""
    if a.claude_md and Path(a.claude_md).read_text(encoding="utf-8").strip():
        names = trace.get("instructions")
        if names is not None and "CLAUDE.md" not in names:
            return False
        if names is None:
            return None
    if a.skill_dir:
        init = (trace["turns"][0].get("loaded") if trace.get("turns") else None) or {}
        if "skills" not in init:
            return None
        return skill_name(a.skill_dir) in init["skills"]
    return True if a.claude_md else None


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


BARE_PROMPT = "You are a coding agent."
BARE_TOOLS = ["Bash", "Read", "Edit"]
MODE_ENV = {"bare-match": "CLAUDE_CODE_SAFE_MODE", "simple": "CLAUDE_CODE_SIMPLE"}


def scoped_tools(tools, cwd=None):
    """Writing allowed in the run folder only. By its full path (// means "from the root"): "./" is wherever the shell is,
    so after `cd work` a run could not save in its own folder (9 of 139 drawing runs had a write refused, 2026-12-26)."""
    where = f"/{os.path.realpath(cwd)}" if cwd else "."
    return [f"{t}({where}/**)" if t in SCOPED else t for t in tools]


def settle_mode(a):
    """Fill in what a short mode needs. Returns a message naming the fix when the options can't work together."""
    if a.append_system_prompt_file and not Path(a.append_system_prompt_file).is_file():
        return f"--append-system-prompt-file {a.append_system_prompt_file} not found"
    if a.api_key_settings and a.mode != "simple":
        return "--api-key-settings is only for --mode simple; leave it out, the other modes use the normal sign-in"
    if a.mode == "normal":
        return None
    given = [n for n, v in (("--claude-md", a.claude_md), ("--skill-dir", a.skill_dir), ("--plugin-dir", a.plugin_dir),
                            ("--extra-files", a.extra_files)) if v]
    if given:
        return (f"--mode {a.mode} turns CLAUDE.md files, skills and plugins off, so {', '.join(given)} would have no effect. "
                "Test that version with --mode normal, or put text back with --append-system-prompt-file")
    a.system_prompt = a.system_prompt or BARE_PROMPT
    a.tools = a.tools or list(BARE_TOOLS)
    if a.mode == "simple":
        a.key_helper = None
        if a.api_key_settings:
            try:
                a.key_helper = json.loads(Path(a.api_key_settings).read_text(encoding="utf-8")).get("apiKeyHelper")
            except (OSError, ValueError, AttributeError):
                return f"--api-key-settings {a.api_key_settings} is not a readable JSON settings file"
            if not a.key_helper:
                return f"--api-key-settings {a.api_key_settings} has no apiKeyHelper; add one, or set ANTHROPIC_API_KEY"
        elif not os.environ.get("ANTHROPIC_API_KEY"):
            return ("simple mode never uses the saved claude.ai sign-in and no API key is set. Set ANTHROPIC_API_KEY, or pass "
                    "--api-key-settings <settings file with apiKeyHelper>, or use --mode bare-match, the closest match on a plan sign-in")
    return None


def run_env(mode, tmp=None):
    """The environment of one run: exactly the switch its mode needs, whatever this shell has set, and its own temp folder."""
    env = {k: v for k, v in os.environ.items() if k not in MODE_ENV.values()}
    if mode in MODE_ENV:
        env[MODE_ENV[mode]] = "1"
    if tmp:  # the first is for Claude Code's own files. The sandbox sets the shell's TMPDIR itself, so the second sets it again
        env.update(CLAUDE_CODE_TMPDIR=tmp, CLAUDE_ENV_FILE=str(Path(tmp) / "env.sh"))
    return env


# Reads outside the run folder are refused to Bash and to the file tools alike. An empty allowedDomains is not enough:
# the Bash tool has an allowed_domains field, and a run that filled it in reached the web (seen 2026-12-25).
# The first setting leaves temp folders open to Bash, and the other runs are in one of them (found by prove_bare.py the
# same day), so those are named, and so are the places a Mac keeps fonts and other people's tools.
WALLS = {"permissions": {"blockReadsOutsideWorkingDirectories": True}, "network": {"allowedDomains": [], "deniedDomains": ["*"]},
         "filesystem": {"denyRead": sorted({"~/", tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir()),
                                            "/opt/homebrew", "/usr/local", "/Library/Fonts", "/System/Library/Fonts"})}}


def own_temp():
    """A temp folder for one walled run, so /tmp can be shut whole. Naming each thing in /tmp instead made the list grow with
    every session on the machine: at 2,797 entries no command could start, and ten drawings were made blind (2026-12-25)."""
    tmp = Path(tempfile.mkdtemp(prefix="trim-manager-temp-")).resolve()
    (tmp / "env.sh").write_text(f"export TMPDIR={shlex.quote(str(tmp))}\n", encoding="utf-8")
    return str(tmp)


def base_settings(a, cwd=None, tmp=None):
    got = json.loads(RUN_SETTINGS)
    if getattr(a, "walls", False):
        got["permissions"] = WALLS["permissions"]
        got["sandbox"].update(network=WALLS["network"], filesystem=dict(WALLS["filesystem"]))
        if cwd:  # its real path: with ".", a program in the run folder could not load its own libraries
            got["sandbox"]["filesystem"]["allowRead"] = [os.path.realpath(cwd)] + ([tmp] if tmp else [])
            # a new list: adding to WALLS itself made it grow with every run, until the command was too long to start
            got["sandbox"]["filesystem"]["denyRead"] = WALLS["filesystem"]["denyRead"] + [os.path.realpath("/tmp")]
        if tmp:
            got["sandbox"]["filesystem"]["allowWrite"] = [tmp]
    return got


def run_settings(a, folder, cwd=None, tmp=None):
    """The sandbox settings, as text. With an apiKeyHelper, a private file instead, so it never shows in a
    process list; only that one key is taken, so the file can't loosen the sandbox."""
    if not getattr(a, "key_helper", None):
        return json.dumps(base_settings(a, cwd, tmp))
    f = Path(folder) / "settings.json"
    f.touch(mode=0o600)
    f.write_text(json.dumps(dict(base_settings(a, cwd, tmp), apiKeyHelper=a.key_helper)), encoding="utf-8")
    return str(f)


def base_command(a, private=None, cwd=None, tmp=None):
    """The `claude -p` command of one run, without its prompt."""
    base = [judge_mod.claude_bin(), "-p", "--output-format", "stream-json", "--verbose",
            "--setting-sources", "project", "--settings", run_settings(a, private, cwd, tmp), "--model", a.model]
    if a.plugin_dir:
        base += ["--plugin-dir", a.plugin_dir]
    if a.allow_tools:
        base += ["--allowed-tools", *scoped_tools(a.allow_tools, cwd)]
    if getattr(a, "system_prompt", None):
        base += ["--system-prompt", a.system_prompt]
    if getattr(a, "append_system_prompt_file", None):
        base += ["--append-system-prompt-file", str(Path(a.append_system_prompt_file).resolve())]
    if getattr(a, "tools", None):
        base += ["--tools", ",".join(a.tools)]
    if getattr(a, "strict_mcp", False):
        base += ["--strict-mcp-config"]
    if getattr(a, "max_run_usd", None):
        base += ["--max-budget-usd", str(a.max_run_usd)]
    if getattr(a, "effort", None):
        base += ["--effort", a.effort]
    return base


def inside_folder(cwd, rel):
    dst = (Path(cwd) / rel).resolve()
    if not dst.is_relative_to(Path(cwd).resolve()):
        raise RuntimeError(f"case file {rel!r} would land outside the run folder; use a path inside it")
    return dst


def clone_tree(src, dst):
    """Copy a folder. On a Mac this shares the bytes on disk, so a 150 MB kit costs half a second and no space."""
    if sys.platform == "darwin" and subprocess.run(["cp", "-Rc", f"{src}/.", str(dst)], capture_output=True).returncode == 0:
        return
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


def keep_files(case, cwd, kept):
    """Copy what the run made to `kept`. A link is never followed: it could point at anything on the machine."""
    shutil.rmtree(kept, ignore_errors=True)
    found = []
    for rel in case.get("collect") or []:
        src = Path(cwd) / rel
        if src.is_file() and not src.is_symlink() and src.resolve().is_relative_to(Path(cwd).resolve()):
            dst = inside_folder(kept, rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
            found.append(rel)
    return found


def run_case_once(case, a, run_index, kept=None):
    holder = tempfile.mkdtemp(prefix=RUNNER_PREFIX)
    cwd = holder
    turns, started = [], time.time()
    mode = getattr(a, "mode", None) or "normal"
    private = tempfile.mkdtemp(prefix="trim-manager-settings-") if getattr(a, "key_helper", None) else None
    tmp = own_temp() if getattr(a, "walls", False) else None
    instructions = None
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
        if getattr(a, "kit", None):
            clone_tree(a.kit, cwd)
        for rel, body in (case.get("files") or {}).items():
            # files the prompt talks about ("the backlog", "the job's log"), so the run can reach the step
            dst = inside_folder(cwd, rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(body, encoding="utf-8")
            if body.startswith("#!"):  # a script the prompt tells the run to start
                dst.chmod(0o755)
        for rel, src in (case.get("copy") or {}).items():
            dst = inside_folder(cwd, rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
        if a.skill_dir:
            dst = Path(cwd) / ".claude" / "skills" / skill_name(a.skill_dir)
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(a.skill_dir, dst)
        base = base_command(a, private, cwd, tmp)
        session = None
        for prompt in [case["prompt"], *case.get("follow_ups", [])]:
            cmd = base + (["--resume", session] if session else []) + ["--", prompt]
            log("turn_start", case=case["id"], run=run_index, turn=len(turns))
            try:
                proc = subprocess.run(cmd, cwd=cwd, env=run_env(mode, tmp), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=a.timeout)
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
        kept_files = keep_files(case, cwd, kept) if kept else []
    finally:
        logs = project_log_dir(cwd)
        if logs.exists() and RUNNER_PREFIX in logs.name:
            instructions = instructions_in_log(logs)
            shutil.rmtree(logs, ignore_errors=True)
        if a.fixture_repo:
            with _git_lock:
                subprocess.run(["git", "-C", a.fixture_repo, "worktree", "remove", "--force", cwd], capture_output=True)
        shutil.rmtree(holder, ignore_errors=True)
        for d in (private, tmp):
            if d:
                shutil.rmtree(d, ignore_errors=True)
    trace = {"turns": turns, "secs": round(time.time() - started, 1), "mode": mode, "instructions": instructions}
    if kept:
        trace["files"] = kept_files
    trace["outside"] = outside_writes(trace, cwd)
    for n in () if tmp else temp_leftovers(trace, TEMP_BEFORE):  # a walled run has a temp folder of its own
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


# How Claude Code words a stop by the plan's limits ("You've hit your session limit · resets 3:45pm").
LIMIT = re.compile(r"(?i)\bhit your\b.{0,40}\blimit\b|\b(?:usage|session|weekly) limit\b")
LIMIT_PAUSE = 600  # seconds between tries; a refused try costs nothing


def hit_limit(trace):
    return any(LIMIT.search(t.get("error") or "") for t in trace.get("turns") or [])


def forbidden(trace, patterns):
    """Each tool call that matches one of --forbid."""
    calls = [f"{x.get('name')} {json.dumps(x.get('input') or {}, ensure_ascii=False)}" for t in trace.get("turns") or [] for x in t.get("tools") or []]
    return [c[:200] for c in calls if any(re.search(p, c) for p in patterns or [])]


def scored_by(command, files):
    """Run a case's own scoring command. (score, "") or (None, why there is none)."""
    if not files:
        return None, "no kept files: the case needs a collect list"
    try:
        r = subprocess.run([w.replace("{files}", str(files)) for w in shlex.split(command)], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as err:
        return None, f"the scoring command did not run: {err}"[:300]
    if r.returncode:
        return None, f"the scoring command failed (exit {r.returncode}): {r.stderr.strip()[-200:]}"
    last = (r.stdout.strip().splitlines() or [""])[-1]
    try:
        n = float(last)
    except ValueError:
        n = -1.0
    if not 0 <= n <= 1:
        return None, f"the scoring command's last line must be a number from 0 to 1, not {last[:80]!r}"
    return n, r.stdout.strip()[-1000:]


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


def score_case(case, trace, a, files=None):
    checks, judge_cost, failed_judge = [], 0.0, False
    errored = any(t.get("error") for t in trace["turns"]) or not trace["turns"]
    for i, e in enumerate(case["expect"]):
        if errored:
            checks.append({"i": i, "kind": e["kind"], "pass": None, "why": "run errored"})
            continue
        if e["kind"] == "scored_by":
            n, why = scored_by(e["value"], files)
            if n is None:
                log("scoring_failed", case=case["id"], check=i, msg=why.replace('"', "'").replace("\n", " "))
                failed_judge = True
            checks.append({"i": i, "kind": "scored_by", "pass": n, "why": why})
        elif e["kind"] == "judged":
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
    problem = settle_mode(a)
    if problem:
        log("error", msg=problem.replace('"', "'"))
        return 2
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
    log("run_start", cases=len(cases), runs=a.runs, version=version, model=a.model, budget=a.budget_usd, mode=a.mode)
    spent, lock, rows = [0.0], threading.Lock(), []

    def one(case, r):
        # The run depends on what Claude is given, not on the checks: changing a check re-scores saved runs.
        shaping = {k: case.get(k) for k in ("id", "prompt", "follow_ups", "files", "skill")}
        if case.get("collect"):
            shaping["collect"] = case["collect"]
        if case.get("copy"):
            shaping["copy"] = {rel: tree_hash(src) for rel, src in case["copy"].items()}
        key = hashlib.sha256(f"{version}|run|{json.dumps(shaping, sort_keys=True)}|{r}".encode()).hexdigest()[:20]
        cache = Path(a.cache_dir) / "runs" / f"{key}.json"
        old = Path(a.cache_dir) / "runs" / (hashlib.sha256(f"{version}|{json.dumps(case, sort_keys=True)}|{r}".encode()).hexdigest()[:20] + ".json")
        if not cache.exists() and old.exists():  # saved before 2026-12-08 under the whole case
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(old.read_text())
        kept = cache.with_suffix(".files") if case.get("collect") else None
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
                trace = run_case_once(case, a, r, kept)
                give_up = time.time() + 3600 * (getattr(a, "wait_for_limit", None) or 0)
                while hit_limit(trace) and time.time() < give_up:
                    log("limit_wait", case=case["id"], run=r, secs=LIMIT_PAUSE, msg="the plan's usage limit stopped this run; it starts again from the beginning after the wait")
                    time.sleep(LIMIT_PAUSE)
                    trace = run_case_once(case, a, r, kept)
            except Exception as err:  # one case failing to start must not lose the others' results
                log("case_failed", case=case["id"], run=r, msg=str(err)[:300])
                trace = {"turns": [{"prompt": case["prompt"], "tools": [], "result": "", "cost": 0.0, "error": f"setup: {err}"}], "secs": 0}
            loaded = version_loaded(a, trace)
            if loaded is False and not any(t.get("error") for t in trace["turns"]):
                log("version_not_loaded", case=case["id"], run=r, fix="the file under test never reached Claude, so this run says nothing about it; "
                    "check that TMPDIR is a plain temp folder, not a session's scratchpad")
            if loaded is not False and not any(t.get("error") for t in trace["turns"]):
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(trace, ensure_ascii=False))
            fresh = True
        checks, score, jcost = score_case(case, trace, a, kept)
        broke = forbidden(trace, getattr(a, "forbid", None))
        if broke:
            log("forbidden", case=case["id"], run=r, calls=len(broke), msg=broke[0].replace('"', "'"), fix="this run gets no score; look at the call")
            score = None
        if version_loaded(a, trace) is False:
            score = None  # it says nothing about the version under test
        cost = (sum(t["cost"] for t in trace["turns"]) if fresh else 0.0) + jcost
        with lock:
            spent[0] += cost
        return {"case": case["id"], "run": r, "held_back": case.get("held_back", False), "version": version,
                "score": score, "checks": checks, "cost": round(cost, 4), "secs": trace["secs"], "cached": not fresh,
                "blocked": sum(len(t.get("denied") or []) for t in trace["turns"]), "trace": str(cache),
                "error": next((t["error"] for t in trace["turns"] if t.get("error")), None),
                "outside": trace.get("outside") or [], "mode": a.mode, "loaded": version_loaded(a, trace), "harm": harm_of(trace), "effort": getattr(a, "effort", None), "walls": bool(getattr(a, "walls", False)),
                "files": str(kept) if kept else None, "forbidden": broke}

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
    r.add_argument("--mode", choices=["normal", "bare-match", "simple"], default="normal", help="how much of Claude Code is on; see the top of this file")
    r.add_argument("--tools", nargs="+", help="the only built-in tools Claude is given (the short modes default to Bash Read Edit)")
    r.add_argument("--strict-mcp", action="store_true", help="keep the account's MCP connectors out of the run")
    r.add_argument("--system-prompt", help="replace Claude Code's own system prompt (the tools' descriptions stay)")
    r.add_argument("--append-system-prompt-file", help="add this file's text to the system prompt; works in every mode")
    r.add_argument("--api-key-settings", help="for --mode simple: a settings file whose apiKeyHelper prints the API key")
    r.add_argument("--max-run-usd", type=float, help="stop any one Claude call at this cost")
    r.add_argument("--walls", action="store_true", help="block reading outside the run folder, and the network")
    r.add_argument("--kit", help="a folder of tools copied into every run folder")
    r.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="how hard Claude thinks; Claude Code's default when unset")
    r.add_argument("--forbid", nargs="+", help="a run whose tool calls match one of these gets no score")
    r.add_argument("--wait-for-limit", type=float, metavar="HOURS", help="wait up to this long when the plan's usage limit stops a run")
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
