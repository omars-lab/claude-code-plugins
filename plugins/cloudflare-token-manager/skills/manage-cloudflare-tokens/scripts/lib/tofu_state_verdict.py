#!/usr/bin/env python3
"""Which way the token state must move so this checkout and LastPass hold the same one.

Usage: tofu_state_verdict.py <local state file> <LastPass copy>   (either may be missing or empty)
Prints one word, for tofu.sh's sync_state:
  same      identical (ignoring trailing newlines, which `lpass show` adds)
  none      neither side has a state
  pull      LastPass is newer (same lineage, higher serial), or only LastPass has one
  push      the local one is newer, or only it exists
  lineage   two different states (lineage differs): a person decides
  conflict  same lineage and serial but different bytes: a person decides
  bad       a side is not JSON
OpenTofu's encrypted state keeps "serial" and "lineage" readable in its header, so this never
needs the passphrase and never sees a token value.
"""
import json
import os
import sys


def head(path):
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        return None
    raw = open(path, "rb").read().rstrip(b"\n")
    try:
        d = json.loads(raw)
        return (d.get("lineage"), int(d.get("serial", -1)), raw)
    except (ValueError, TypeError):
        return "bad"


def verdict(local, remote):
    L, R = head(local), head(remote)
    if L == "bad" or R == "bad":
        return "bad"
    if L is None and R is None:
        return "none"
    if L is None:
        return "pull"
    if R is None:
        return "push"
    if L[2] == R[2]:
        return "same"
    if L[0] != R[0]:
        return "lineage"
    if L[1] > R[1]:
        return "push"
    if L[1] < R[1]:
        return "pull"
    return "conflict"


if __name__ == "__main__":
    print(verdict(sys.argv[1], sys.argv[2]))
