"""Ask a model for a shorter wording of one part of a document.

Only the proposal: weigh.py --reword runs the part's own test cases on it and keeps it only when the
score holds. Each answer is cached by a hash of the prompt, so a rerun asks nothing twice.
"""
import hashlib
import json
import subprocess
from pathlib import Path

import judge as judge_mod

SCHEMA = json.dumps({"type": "object", "properties": {"shorter": {"type": "string"}}, "required": ["shorter"]})

GUIDE = """You shorten one part of an instruction file that an AI coding assistant reads.

- Keep every instruction in it: each thing to do or not do, each condition, each named tool, file
  or command, and each number. Drop only what repeats, explains at length, or gives an example the
  instruction doesn't need.
- Keep the file's voice: plain everyday words, the point first.
- Keep any Markdown it starts with (a list marker, bold lead-in) so it fits in the same place.
- If it can't get shorter without losing an instruction, return it unchanged.
- Return only the new wording."""


def shorten(text, context, model, cache_dir, timeout=300):
    """A shorter wording of `text`, or None when the model gives none shorter (in words)."""
    prompt = f"{GUIDE}\n\n## The section it sits in\n\n{context}\n\n## Shorten this\n\n{text}\n"
    key = hashlib.sha256("\0".join([prompt, model]).encode()).hexdigest()[:20]
    cache = Path(cache_dir) / "reword" / f"{key}.json"
    if cache.exists():
        out = json.loads(cache.read_text())
    else:
        cmd = [judge_mod.claude_bin(), "-p", "--safe-mode", "--no-session-persistence", "--tools", "", "--model", model,
               "--output-format", "json", "--json-schema", SCHEMA, prompt]
        for _ in (1, 2):
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if proc.returncode == 0:
                break
        if proc.returncode != 0:
            raise RuntimeError(f"reword call failed twice (exit {proc.returncode}): stdout={proc.stdout[-300:]!r} stderr={proc.stderr[-200:]!r}")
        data = json.loads(proc.stdout)
        short = (data.get("structured_output") or {}).get("shorter")
        if not isinstance(short, str):
            raise RuntimeError(f"reword gave no 'shorter' field: {proc.stdout[-300:]}")
        out = {"shorter": short.strip(), "cost": data.get("total_cost_usd", 0.0)}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, ensure_ascii=False))
        out = dict(out, fresh=True)
    short = out["shorter"]
    if not short or len(short.split()) >= len(text.split()):
        return None, out.get("cost", 0.0) if out.get("fresh") else 0.0
    return short, out.get("cost", 0.0) if out.get("fresh") else 0.0
