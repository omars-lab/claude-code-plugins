#!/usr/bin/env python3
"""Turn the rules in a CLAUDE.md that say where they came from into batches for the case-writer.

    origin_cases.py prepare --doc CLAUDE.md --out-dir <scratch>/batches-claude-md [--batch-size 8]
    origin_cases.py list    --doc CLAUDE.md
    origin_cases.py selftest

Many rules end with their origin: a dated note of what the person said and what had just gone
wrong, like "(Sam, 2026-11-20: \"...\". This came after ...)". That story is a ready-made test: a
request where the old mistake could happen again, and what the rule says to do instead.

Each section (a heading and its text) holding at least one dated parenthetical becomes one
entry, in the same batch format write_evals.py writes, so the same case-writer agent and the
same `write_evals.py merge` (with its copied-words check) apply. Sections without a story are
listed by `list`, so the report can say which rules only session mining can test.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "weigh-sentences" / "scripts"))
import units as U  # noqa: E402

ORIGIN = re.compile(r"\(([^()]*?\b\d{4}-\d{2}-\d{2}\b[^()]*?(?:\([^()]*\)[^()]*?)*)\)", re.S)


def sections(text):
    atoms, root = U.parse(text)
    out = []
    for u in U.walk(root):
        if u.kind != "section":
            continue
        own = [c for c in u.children if c.kind != "section"]
        body = "".join(atoms[i] for c in own for i in c.atoms)
        heading = u.label
        stories = [m.group(1).strip() for m in ORIGIN.finditer(body)]
        rule = ORIGIN.sub("", body).strip()
        out.append({"heading": heading, "rule": rule, "stories": stories})
    return out


def cmd_prepare(a):
    secs = [s for s in sections(Path(a.doc).read_text(encoding="utf-8")) if s["stories"]]
    if not secs:
        print("ev=error msg=\"no dated origin notes found; this file's rules can only be tested from mined sessions\"", file=sys.stderr)
        return 2
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    text = Path(a.doc).read_text(encoding="utf-8")
    chunks = [secs[i:i + a.batch_size] for i in range(0, len(secs), a.batch_size)]
    for n, chunk in enumerate(chunks, 1):
        path = out / f"batch-{n:03d}.json"
        batch = {
            "skill": "claude-md",
            "answers": str(path.with_suffix(".answers.json")),
            "skill_md": text,
            "make_up": 0,
            "mode": "origin-story",
            "uses": [{"trigger": " / ".join(s["stories"]), "args": s["heading"], "after": [], "signals": ["origin-story"], "how": "rule"} for s in chunk],
        }
        path.write_text(json.dumps(batch, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ev=prepared rules_with_stories={len(secs)} batches={len(chunks)} out={out}", file=sys.stderr)
    return 0


def cmd_list(a):
    for s in sections(Path(a.doc).read_text(encoding="utf-8")):
        print(f"{'story' if s['stories'] else 'none ':5}  {len(s['stories'])}  {s['heading'][:80]}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("--doc", required=True)
    pr.add_argument("--out-dir", required=True)
    pr.add_argument("--batch-size", type=int, default=8)
    ls = sub.add_parser("list")
    ls.add_argument("--doc", required=True)
    sub.add_parser("selftest")
    a = p.parse_args(argv)
    if a.cmd == "selftest":
        import unittest
        here = Path(__file__).resolve().parent
        suite = unittest.defaultTestLoader.discover(str(here), pattern="test_origin_cases.py")
        return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1
    return {"prepare": cmd_prepare, "list": cmd_list}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
