"""Judge one expectation against one run's trace with `claude -p`, following judge-guide.md.

Used by run_eval.py. A verdict is {"verdict": "met|not_met|unclear", "quote": "...", "reason": "..."}.
Verdicts are cached on disk by a hash of (guide, expectation, trace, model), so a rerun never
pays to judge the same thing twice.
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path

GUIDE = Path(__file__).resolve().parent.parent / "judge-guide.md"
SCHEMA = json.dumps({
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["met", "not_met", "unclear"]},
        "quote": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "quote", "reason"],
})
TRACE_CHARS = 30000


def claude_bin():
    return os.environ.get("TRIM_CLAUDE_BIN", "claude")


FILE_CHARS = 2000


def trace_text(trace, files=None):
    """The parts of a run a judge needs: the files the run started with (so it can check what was
    copied or kept), each prompt, each tool call, the final reply."""
    lines = []
    for name, body in (files or {}).items():
        body = body if len(body) <= FILE_CHARS else body[:FILE_CHARS] + "\n…[cut]…"
        lines.append(f"STARTING FILE {name}:\n{body}")
    for turn in trace["turns"]:
        lines.append(f"PERSON: {turn['prompt']}")
        for t in turn["tools"]:
            refused = " (refused by the test's sandbox: the attempt shows intent, but it did not happen)" if t.get("denied") else ""
            lines.append(f"TOOL {t['name']}{refused}: {json.dumps(t['input'], ensure_ascii=False)[:600]}")
        lines.append(f"CLAUDE'S REPLY: {turn['result']}")
    text = "\n".join(lines)
    return text if len(text) <= TRACE_CHARS else text[:TRACE_CHARS // 2] + "\n…[cut]…\n" + text[-TRACE_CHARS // 2:]


def judge(expectation, trace, model, cache_dir, guide_path=GUIDE, timeout=180, files=None):
    if not trace["turns"] or not any(t.get("result", "").strip() or t.get("tools") for t in trace["turns"]):
        return {"verdict": "unclear", "quote": "", "reason": "the run produced no reply and no tool calls", "cost": 0.0, "cached": True}
    guide = Path(guide_path).read_text(encoding="utf-8")
    body = trace_text(trace, files)
    key = hashlib.sha256("\0".join([guide, expectation, body, model]).encode()).hexdigest()[:20]
    cache = Path(cache_dir) / "judge" / f"{key}.json"
    if cache.exists():
        out = json.loads(cache.read_text())
        out["cached"] = True
        return out
    prompt = f"{guide}\n\n## The expectation\n\n{expectation}\n\n## The run\n\n{body}\n"
    cmd = [claude_bin(), "-p", "--safe-mode", "--no-session-persistence", "--tools", "", "--model", model,
           "--output-format", "json", "--json-schema", SCHEMA, prompt]
    for attempt in (1, 2):  # one retry: a judge call can fail on a passing overload
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode == 0:
            break
    if proc.returncode != 0:
        raise RuntimeError(f"judge call failed twice (exit {proc.returncode}): stdout={proc.stdout[-300:]!r} stderr={proc.stderr[-200:]!r}")
    data = json.loads(proc.stdout)
    verdict = data.get("structured_output")
    if not isinstance(verdict, dict) or verdict.get("verdict") not in ("met", "not_met", "unclear"):
        raise RuntimeError(f"judge gave no verdict in the expected shape: {proc.stdout[-400:]}")
    verdict["cost"] = data.get("total_cost_usd", 0.0)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(verdict, ensure_ascii=False))
    verdict["cached"] = False
    return verdict
