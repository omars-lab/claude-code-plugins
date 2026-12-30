#!/usr/bin/env python3
"""Read a repo's tokens.tf (the locals block the shared core uses) into names, never values.

Usage: tokens_file.py <tokens.tf>      prints JSON:
  {"user":    {"<key>": {"name": "...", "env": "VAR"}},
   "account": {"<key>": {"name": "...", "env": "VAR"}},
   "r2":      {"<key>": {"name": "...", "env_id": "VAR", "env_secret": "VAR", "bucket": "..."}}}

Library: import tokens_file; tokens_file.read(path)

Each token block must start with `name = "..."` and put its env field(s) on the next line(s), as
the core's header says. Entries are given to the map (user_tokens, account_tokens, r2_tokens) whose
`<map> = {` comes last before them. Comment lines are ignored. Exit 2 if the file can't be read or
names no token.
"""
from __future__ import annotations

import json
import re
import sys

MAPS = {"user_tokens": "user", "account_tokens": "account", "r2_tokens": "r2"}
SECTION = re.compile(r"^\s*(user_tokens|account_tokens|r2_tokens)\s*=\s*\{", re.M)
PLAIN = re.compile(r'^\s*(\w+)\s*=\s*\{\s*\n?\s*name\s*=\s*"([^"]+)"\s*\n\s*env\s*=\s*"([^"]+)"', re.M)
R2 = re.compile(r'^\s*(\w+)\s*=\s*\{\s*\n?\s*name\s*=\s*"([^"]+)"\s*\n\s*env_id\s*=\s*"([^"]+)"\s*\n'
                r'\s*env_secret\s*=\s*"([^"]+)"\s*\n\s*bucket\s*=\s*"([^"]+)"', re.M)


def _strip_comments(text: str) -> str:
    return "\n".join("" if re.match(r"^\s*(#|//)", line) else line for line in text.splitlines())


def read(path: str) -> dict[str, dict]:
    text = _strip_comments(open(path, encoding="utf-8").read())
    starts = [(m.start(), MAPS[m.group(1)]) for m in SECTION.finditer(text)]
    out: dict[str, dict] = {"user": {}, "account": {}, "r2": {}}

    def section(pos: int) -> str | None:
        owner = None
        for start, kind in starts:
            if start <= pos:
                owner = kind
        return owner

    for m in PLAIN.finditer(text):
        kind = section(m.start())
        if kind in ("user", "account"):
            out[kind][m.group(1)] = {"name": m.group(2), "env": m.group(3)}
    for m in R2.finditer(text):
        if section(m.start()) == "r2":
            out["r2"][m.group(1)] = {"name": m.group(2), "env_id": m.group(3),
                                    "env_secret": m.group(4), "bucket": m.group(5)}
    return out


def env_names(tokens: dict[str, dict]) -> list[str]:
    """Every .env variable the file names, in file order by kind."""
    names = [t["env"] for kind in ("user", "account") for t in tokens[kind].values()]
    names += [v for t in tokens["r2"].values() for v in (t["env_id"], t["env_secret"])]
    return names


if __name__ == "__main__":
    try:
        got = read(sys.argv[1])
    except (IndexError, OSError) as e:
        print(f"tokens_file: cannot read the tokens file ({e})", file=sys.stderr)
        sys.exit(2)
    if not any(got.values()):
        print(f"tokens_file: {sys.argv[1]} names no token (see the core's header for the shape)", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(got, indent=1, sort_keys=True))
