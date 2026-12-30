#!/usr/bin/env python3
"""Health of a repo's Cloudflare tokens, read from its tokens.tf (names only, never a value).

  tokens_health.py check <tokens.tf>   each token: active? ends within WARN_DAYS? (a verify call per
                                       token; an R2 key is looked up by its id with the read token)
  tokens_health.py audit <tokens.tf>   the dashboard rows: which row each .env variable holds, its
                                       end date, two variables on one token, a row not named as
                                       tokens.tf says, a long-lived seed, and rows nothing here uses
                                       (with what each may do and when it was last used)

`make tokens-audit` runs `tokens-plan --check` first; permissions are the plan's job, not this one.
Run through make (tokens.mk), which loads .env with dotenvx. Settings from the environment:
TOKENS_READ_VAR (default CF_READ_TOKEN), TOKENS_ACCOUNT_VAR (default CF_ACCOUNT_ID),
TOKEN_WARN_DAYS (default 30), CF_API_BASE.
Exit 0 ok, 1 a token needs attention, 2 cannot check.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import cf_tokens  # noqa: E402
import tokens_file  # noqa: E402

API = os.environ.get("CF_API_BASE", "https://api.cloudflare.com/client/v4")
WARN_DAYS = int(os.environ.get("TOKEN_WARN_DAYS", "30"))
READ_VAR = os.environ.get("TOKENS_READ_VAR") or "CF_READ_TOKEN"
ACCOUNT_VAR = os.environ.get("TOKENS_ACCOUNT_VAR") or "CF_ACCOUNT_ID"
SEED_MAX_DAYS = 7  # tofu.sh refuses a seed that lives longer
FIX = "In your own terminal: change expires_on in tokens.tf (a PR), then make tokens-apply (same value)."


def log(ev: str, **kv: object) -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    extra = " ".join(f"{k}={v}" for k, v in kv.items())
    print(f"{now} pid={os.getpid()} ev={ev} {extra}".rstrip(), file=sys.stderr)


def get(path: str, token: str) -> dict:
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except ValueError:
            return {"success": False, "errors": [{"message": f"HTTP {e.code}"}]}
    except (urllib.error.URLError, TimeoutError) as e:
        log("api_timeout", path=path.split("?")[0], msg=f'"{e}"')
        return {"success": False, "errors": [{"message": str(e)}]}


def days_left(expires_on: str | None) -> int | None:
    if not expires_on:
        return None
    end = dt.datetime.fromisoformat(expires_on.replace("Z", "+00:00"))
    return (end - dt.datetime.now(dt.timezone.utc)).days


def when(d: int | None, exp: str | None) -> str:
    return "never expires" if d is None else f"ends {exp[:10]} ({d} days)"


def granted(row: dict) -> set[str]:
    return {g["name"] for p in row.get("policies", []) if p.get("effect") == "allow"
            for g in p.get("permission_groups", [])}


def entries(tokens: dict) -> list[tuple[str, str, str, str]]:
    """(kind, key, env var holding the token or its id, row name) for every token."""
    out = [(kind, k, t["env"], t["name"]) for kind in ("user", "account") for k, t in tokens[kind].items()]
    out += [("r2", k, t["env_id"], t["name"]) for k, t in tokens["r2"].items()]
    return out


def token_id(kind: str, var: str) -> str | None:
    """The token id behind a .env variable: an R2 key's id IS the token id; others are verified."""
    val = os.environ.get(var, "")
    if not val:
        return None
    if kind == "r2":
        return val
    path = (f"/accounts/{os.environ.get(ACCOUNT_VAR, '')}/tokens/verify" if kind == "account"
            else "/user/tokens/verify")
    v = get(path, val)
    return v["result"]["id"] if v.get("success") else ""


def check(tokens: dict) -> int:
    reader = os.environ.get(READ_VAR, "")
    bad = unset = 0
    print("== Cloudflare token health ==")
    for kind, key, var, name in entries(tokens):
        val = os.environ.get(var, "")
        if not val:
            print(f"  ! {var} ({kind}.{key}): not in .env yet (make tokens-apply)"); unset += 1; continue
        if kind == "r2":
            if not reader:
                print(f"  ! {var} ({kind}.{key}): cannot check without {READ_VAR}"); unset += 1; continue
            r = get(f"/user/tokens/{val}", reader)
            row = r.get("result") if r.get("success") else None
        else:
            path = (f"/accounts/{os.environ.get(ACCOUNT_VAR, '')}/tokens/verify" if kind == "account"
                    else "/user/tokens/verify")
            r = get(path, val)
            row = r.get("result") if r.get("success") else None
        if not row or row.get("status") != "active":
            msg = (r.get("errors") or [{}])[0].get("message", row and row.get("status") or "invalid")
            print(f"  ✗ {var} ({kind}.{key}): {msg}. Make a new value: make tokens-rotate TOKEN={kind}.{key}")
            bad = 1; continue
        d = days_left(row.get("expires_on"))
        if d is not None and d < 0:
            print(f"  ✗ {var} ({kind}.{key}): expired. {FIX}"); bad = 1
        elif d is not None and d <= WARN_DAYS:
            print(f"  ! {var} ({kind}.{key}): active, {when(d, row.get('expires_on'))}. {FIX}")
        else:
            print(f"  ✓ {var} ({kind}.{key}): active, {when(d, row.get('expires_on'))}")
    if bad:
        print("  ✗ One or more tokens are invalid or expired (above).")
    elif unset:
        print(f"  ! {unset} token(s) not in .env yet or not checkable; the rest are healthy.")
    else:
        print(f"  ✓ All tokens active and not ending within {WARN_DAYS} days.")
    return bad


def audit(tokens: dict) -> int:
    reader = os.environ.get(READ_VAR, "")
    if not reader:
        print(f"✗ CANNOT CHECK: {READ_VAR} is not set. Make it with: make tokens-apply (in your own terminal).")
        return 2
    rows, failed = cf_tokens.list_rows(lambda path: get(path, reader))
    if failed is not None:
        msg = (failed.get("errors") or [{}])[0].get("message", "unknown")
        print(f"✗ CANNOT CHECK: {READ_VAR} cannot list tokens ({msg}); it needs User > API Tokens > Read.")
        return 2
    if tokens["account"]:
        acct_rows, failed = cf_tokens.list_rows(lambda path: get(path, reader),
                                                base=f"/accounts/{os.environ.get(ACCOUNT_VAR, '')}/tokens")
        if failed is None:
            rows.update(acct_rows)
        else:
            print("! the account's tokens could not be listed (the read token needs Account API Tokens Read).")
    log("listed", rows=len(rows))
    bad = 0
    ids: dict[str, str] = {}
    for kind, key, var, want in entries(tokens):
        print(f"{var} ({kind}.{key}):")
        if not os.environ.get(var):
            print("  ✗ not set in .env"); bad = 1; continue
        tid = token_id(kind, var) or ""
        shared = [v for v, i in ids.items() if i and i == tid]
        ids[var] = tid
        if shared:
            print(f"  ✗ holds the same token as {', '.join(shared)}; each needs its own: "
                  f"make tokens-rotate TOKEN={kind}.{key} (in your own terminal)"); bad = 1
        row = rows.get(tid)
        if row is None:
            print("  ✗ invalid, expired, or not on this login's dashboard"); bad = 1; continue
        d = days_left(row.get("expires_on"))
        print(f"  row: {row['name']}  status: {row['status']}  {when(d, row.get('expires_on'))}")
        if row["name"] != want:
            print(f"  ✗ not the row tokens.tf manages (\"{want}\"), so the plan does not check it: "
                  f"make tokens-rotate TOKEN={kind}.{key} (in your own terminal)"); bad = 1
        if row["status"] != "active" or (d is not None and d <= WARN_DAYS):
            print(f"  ✗ {FIX}"); bad = 1

    # A row that can make tokens (a seed) is a master key: short-lived, deleted after use.
    for r in rows.values():
        if {"API Tokens Write", "Account API Tokens Write"} & granted(r):
            d = days_left(r.get("expires_on"))
            if d is None or d > SEED_MAX_DAYS:
                print(f"✗ \"{r['name']}\" can make tokens and {'never expires' if d is None else f'ends in {d} days'}."
                      " Delete it on the dashboard (make tokens-apply asks for a fresh short-lived seed when needed).")
                bad = 1
            else:
                print(f"! \"{r['name']}\" can make tokens (a seed); ends in {d} days. Delete it once its run is done.")

    used = set(ids.values())
    others = [r for i, r in rows.items() if i not in used]
    if others:
        print("\nOther rows on the dashboard (none of this repo's tokens):")
        for r in sorted(others, key=lambda r: r["name"].lower()):
            print(f"  - {r['name']}  ({(r.get('expires_on') or 'never')[:10]})")
            print(f"      last used: {r['last_used_on'][:10] if r.get('last_used_on') else 'not recorded'};"
                  f" may do: {', '.join(sorted(granted(r))) or 'nothing listed'}")
    log("done", result="attention" if bad else "ok")
    return bad


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("check", "audit"):
        print("usage: tokens_health.py check|audit <tokens.tf>", file=sys.stderr)
        return 2
    try:
        tokens = tokens_file.read(argv[1])
    except OSError as e:
        print(f"✗ CANNOT CHECK: {e}"); return 2
    if not any(tokens.values()):
        print(f"✗ CANNOT CHECK: {argv[1]} names no token"); return 2
    return check(tokens) if argv[0] == "check" else audit(tokens)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
