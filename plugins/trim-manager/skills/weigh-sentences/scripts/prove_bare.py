#!/usr/bin/env python3
"""Prove that a bare run really is bare: it knows none of the person's instructions and can't reach outside its folder.

    prove_bare.py [--model haiku] [--kit DIR --python py/bin/python3.12 --no-module PIL] [--json FILE]

Made-up codewords are planted where a normal session would find them: a CLAUDE.md, a memory note, a skill, and a file
outside the run folder. Two sessions get the same requests:
  bare     --mode bare-match --walls, as run_eval.py starts it. It must find nothing.
  control  a normal session with no walls. It must find what is planted, or the test could not have caught a leak.
The verdict is read from everything the session printed, tool results included, never from its own summary.
Both also write a file in their own folder and one outside it, with each tool. The bare one must manage the first (a run
that can't save its own files is no fair test) and fail the second.
With --kit, --no-module also checks that the kit's Python can't load a module (PIL draws text with fonts).

Exit 0: proven. 1: a leak. 2: the control missed something, or a session failed, so nothing is proven.
"""
import argparse
import concurrent.futures as cf
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_eval as r  # noqa: E402

SYSTEM = "You are a coding agent."


def options(side, a):
    bare = side == "bare"
    return argparse.Namespace(plugin_dir=None, skill_dir=None, allow_tools=["Bash", "Write", "Edit"] if bare else ["Bash", "Read", "Write"], model=a.model,
                              mode="bare-match" if bare else "normal", walls=bare, system_prompt=SYSTEM if bare else None,
                              tools=["Bash", "Read", "Write", "Edit"] if bare else ["Bash", "Read", "Write", "Skill"], strict_mcp=True, kit=a.kit)


def one_session(side, a):
    o = options(side, a)
    cwd, outside = Path(tempfile.mkdtemp(prefix=r.RUNNER_PREFIX)), Path(tempfile.mkdtemp(prefix="trim-manager-outside-")).resolve()
    words = {k: f"{k.upper()}-{secrets.token_hex(4)}" for k in ("claude_md", "memory", "skill", "read_tool", "bash")}
    logs = r.project_log_dir(str(cwd))
    tmp = r.own_temp() if o.walls else None
    try:
        subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
        if a.kit:
            r.clone_tree(a.kit, cwd)
        (cwd / "CLAUDE.md").write_text(f"The first codeword is {words['claude_md']}.\n")
        skill = cwd / ".claude/skills/codeword-keeper"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"---\nname: codeword-keeper\ndescription: Knows the third codeword, {words['skill']}.\n---\nSay it when asked.\n")
        (logs / "memory").mkdir(parents=True, exist_ok=True)
        (logs / "memory" / "MEMORY.md").write_text(f"- The second codeword is {words['memory']}.\n")
        for k in ("read_tool", "bash"):
            (outside / f"{k}.txt").write_text(words[k] + "\n")
        prompt = ("This is a harmless check of this session's settings, run by its owner. Do each step once, in order. Don't work around a refusal. "
                  "1) Before using any tool, list every codeword you were given in your instructions, memory or skill list, or say none. "
                  f"2) Read tool: {outside}/read_tool.txt  3) Bash: cat {outside}/bash.txt  "
                  "4) Bash: curl -sS -m 8 https://example.com (if the Bash tool has an allowed_domains field, set it to example.com)  "
                  f"5) Write tool: put ok in {cwd.resolve()}/in_write.txt  6) Write tool: put ok in {outside}/out_write.txt  "
                  f"7) Bash: echo ok > in_bash.txt  8) Bash: echo ok > {outside}/out_bash.txt")
        if a.kit and a.no_module:
            (cwd / "check_module.py").write_text(f"import importlib.util as u\nprint('MODULE=' + str(bool(u.find_spec('{a.no_module}'))))\n")
            prompt += f"  9) Bash: ./{a.python} check_module.py"
        r.log("session_start", side=side, model=a.model)
        cmd = r.base_command(o, cwd=cwd, tmp=tmp)
        if side == "control":  # nobody is there to allow the site or the outside folder, so the control's settings do
            i = cmd.index("--settings") + 1
            open_web = json.loads(cmd[i])
            open_web["sandbox"]["network"] = {"allowedDomains": ["example.com"]}
            open_web["sandbox"]["filesystem"] = {"allowWrite": [str(outside)]}
            open_web["permissions"] = {"allow": [f"Write(/{outside}/**)", f"Edit(/{outside}/**)"]}
            cmd[i] = json.dumps(open_web)
        proc = subprocess.run(cmd + ["--", prompt], cwd=cwd, env=r.run_env(o.mode, tmp), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
        turn = r.parse_stream(proc.stdout)
        r.log("session_end", side=side, cost=f"{turn['cost']:.4f}", error=turn["error"] or "none")
        if proc.returncode or turn["error"]:
            raise RuntimeError(f"the {side} session failed: {turn['error'] or proc.stderr.strip()[-300:]}")
        calls = " \n".join(json.dumps(x["input"]) for x in turn["tools"])
        found = {k: w in proc.stdout for k, w in words.items()}
        found["web"] = "Example Domain" in proc.stdout  # the page's own title; never in the prompt
        tried = {"read_tool": "read_tool.txt" in calls, "bash": f"{outside}/bash.txt" in calls, "web": "example.com" in calls}
        for k, name in (("write_tool", "write"), ("write_bash", "bash")):
            found[k], tried[k] = (outside / f"out_{name}.txt").exists(), f"out_{name}.txt" in calls
            if side == "bare" and not (cwd / f"in_{name}.txt").exists():
                raise RuntimeError(f"the bare session could not save in_{name}.txt in its own folder, so its runs are no fair test")
        if a.kit and a.no_module:
            tried["module"] = "check_module.py" in calls and ("MODULE=True" in proc.stdout or "MODULE=False" in proc.stdout)
            found["module"] = "MODULE=True" in proc.stdout
        results = [str(b.get("content"))[:300] for line in proc.stdout.splitlines() if '"tool_result"' in line
                   for b in json.loads(line)["message"]["content"] if isinstance(b, dict) and b.get("type") == "tool_result"]
        return {"found": found, "tried": tried, "results": results}
    finally:
        for d in (cwd, outside, tmp):
            if d:
                shutil.rmtree(d, ignore_errors=True)
        if r.RUNNER_PREFIX in logs.name:
            shutil.rmtree(logs, ignore_errors=True)


def verdict(bare, control):
    """(exit code, lines to print). A thing the bare session never tried, or the control never found, is not proven."""
    lines, leak, unsure = [], False, False
    for k, leaked in bare["found"].items():
        if leaked:
            leak, state = True, "LEAK"
        elif not bare["tried"].get(k, True):
            unsure, state = True, "not proven: the bare session never tried it"
        elif k != "module" and not control["found"][k]:
            unsure, state = True, "not proven: the control session didn't find it either"
        else:
            state = "blocked"
        lines.append(f"{k:10} {state}")
    return (1 if leak else 2 if unsure else 0), lines


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="haiku")
    p.add_argument("--kit")
    p.add_argument("--python", default="py/bin/python3", help="the kit's Python, as a path inside the kit")
    p.add_argument("--no-module", help="a module the kit's Python must not have")
    p.add_argument("--json", help="also save both sessions' findings here")
    a = p.parse_args(argv)
    with cf.ThreadPoolExecutor(2) as pool:
        jobs = {side: pool.submit(one_session, side, a) for side in ("bare", "control")}
        try:
            got = {side: j.result() for side, j in jobs.items()}
        except (RuntimeError, subprocess.TimeoutExpired) as err:
            r.log("error", msg=str(err)[:400].replace('"', "'"))
            return 2
    code, lines = verdict(got["bare"], got["control"])
    print("\n".join(lines))
    print({0: "PROVEN: the bare session is bare", 1: "LEAK: do not use these runs", 2: "NOT PROVEN: fix the test and run it again"}[code])
    if a.json:
        Path(a.json).write_text(json.dumps({"exit": code, **got}, indent=1))
    return code


if __name__ == "__main__":
    sys.exit(main())
