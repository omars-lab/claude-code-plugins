#!/usr/bin/env python3
"""Find things in the code that the docs don't mention, from .claude/docs-map.json.

Modes, one per way of wiring it (the A/B arms):
  remind      Stop hook. Prints a reminder and exits 0. Claude Code shows a Stop hook's plain output only
              in the transcript, so Claude never sees it. This is how the living-docs reminder was wired.
  block       Stop hook. Returns {"decision": "block", "reason": ...} naming each missing item, so Claude
              has to answer before the session ends. Lets the session end the second time
              (stop_hook_active), so it can't loop.
  after-edit  PostToolUse hook. After an edit to a mapped code file, exit 2 with the missing items on
              stderr, which Claude Code hands to Claude. This is how the feature FAQ hook is wired.
"""
import json, os, re, sys
from pathlib import Path

mode = sys.argv[1] if len(sys.argv) > 1 else "remind"
root = Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
try:
    event = json.load(sys.stdin)
except ValueError:
    event = {}
mapping = json.loads((root / ".claude" / "docs-map.json").read_text())

def gaps(only=None):
    out = []
    for m in mapping:
        if only and not only.endswith(m["code"]):
            continue
        code, doc = root / m["code"], root / m["doc"]
        if not code.exists():
            continue
        text = doc.read_text() if doc.exists() else ""
        for g in re.findall(m["pattern"], code.read_text()):
            item = m["format"].format(*(g if isinstance(g, tuple) else (g,)))
            if item not in text:
                out.append(f'{m["doc"]} is missing {item} (it is in {m["code"]})')
    return out

if mode == "after-edit":
    found = gaps((event.get("tool_input") or {}).get("file_path", ""))
    if found:
        print("The docs are behind the code. Update them before you finish:\n" + "\n".join(f"- {g}" for g in found), file=sys.stderr)
        sys.exit(2)
    sys.exit(0)

found = gaps()
if not found:
    sys.exit(0)
if mode == "block":
    if event.get("stop_hook_active"):
        sys.exit(0)
    print(json.dumps({"decision": "block", "reason": "The docs are behind the code. Update them, then finish:\n" + "\n".join(f"- {g}" for g in found)}))
    sys.exit(0)
print("## Living-docs reminder\n\nYou edited files with related living artifacts. Before handing back, verify each item:\n" + "\n".join(f"- [ ] {g}" for g in found))
sys.exit(0)
