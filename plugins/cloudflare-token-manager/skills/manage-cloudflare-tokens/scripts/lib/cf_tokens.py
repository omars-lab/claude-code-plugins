"""cf_tokens.py — the one reader of Cloudflare's paged token list (tokens-audit.py).

Library use (scripts put scripts/lib on sys.path):
    import cf_tokens
    rows, failed = cf_tokens.list_rows(lambda path: get(path, token))
"""
from __future__ import annotations

from typing import Callable

PER_PAGE = 50
MAX_PAGES = 40


def list_rows(fetch: Callable[[str], dict], base: str = "/user/tokens") -> tuple[dict[str, dict], dict | None]:
    """Every token row by id under base (user tokens, or /accounts/<id>/tokens), following
    pages. On a failed page: ({}, that response)."""
    rows: dict[str, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        listing = fetch(f"{base}?per_page={PER_PAGE}&page={page}")
        if not listing.get("success"):
            return {}, listing
        got = listing.get("result") or []
        rows.update({r["id"]: r for r in got})
        total = (listing.get("result_info") or {}).get("total_pages")
        if not got or (page >= int(total) if total else len(got) < PER_PAGE):
            break
    return rows, None
