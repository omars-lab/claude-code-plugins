"""The review page for one trim: the document as it is, with each proposed cut struck through and each
shorter wording beside its original, every part carrying its label, its score change and the cases
that guard it.

Each part is its own element with a stable id (data-unit), so a page comment lands on exactly the
part it is about. weigh.py writes it as review.html next to report.md; serve it with page comments
on (see the trim-skill and trim-claude-md pages).
"""
import html
import re

import units as U

STATE = {  # label -> (css class, plain words shown on the chip)
    "not needed": ("cut", "proposed cut: its cases still pass without it"),
    "shorter works": ("reworded", "proposed shorter wording: its cases still pass"),
    "needed": ("kept", "needed: its cases fail without it"),
    "needed (only together)": ("kept", "kept: cutting it with the others failed the final check"),
    "untested": ("untested", "untested: no case touches it, so it is kept"),
    "protected": ("protected", "protected by rule (secrets, privacy, never commit)"),
    "can't tell": ("untested", "can't tell: the judge couldn't decide, so it is kept"),
    "split": ("kept", "cutting all of this hurt its cases, so each part inside was judged on its own"),
}

CSS = """
body{font:15px/1.5 -apple-system,system-ui,sans-serif;max-width:980px;margin:2rem auto;padding:0 1rem;color:#1d1d1f}
h1{font-size:1.4rem} .summary{background:#f5f5f7;padding:.8rem 1rem;border-radius:8px}
.legend span{margin-right:1rem} .part{white-space:pre-wrap;padding:.15rem .4rem;margin:.1rem 0;border-left:4px solid transparent}
.cut{background:#fff1f0;border-color:#e5484d} .cut .text{text-decoration:line-through;color:#8a8a8e}
.reworded{background:#effaf3;border-color:#30a46c} .reworded .old{text-decoration:line-through;color:#8a8a8e}
.reworded .new{display:block;margin-top:.3rem;font-weight:500}
.kept{border-color:#3e63dd} .untested,.protected{border-color:#d0d0d5}
.chip{display:inline-block;font:12px/1.4 -apple-system,sans-serif;background:#fff;border:1px solid #d0d0d5;border-radius:10px;padding:0 .5rem;margin-left:.4rem;white-space:normal}
.h{font-weight:700;font-size:1.15em} code{font:.9em ui-monospace,monospace;background:#f2f2f5;padding:0 .2rem;border-radius:3px}
.cases{font-size:12px;color:#6e6e73;white-space:normal;margin:.2rem 0 .3rem}
"""


def md(text):
    """Show a part of the file the way a reader sees it: bold, code and headings drawn, and a line the
    source wrapped at 100 columns joined back up. List items and blank lines keep their own lines."""
    out = []
    for line in text.split("\n"):
        starts_own = not out or not line.strip() or not out[-1].strip() or out[-1].lstrip().startswith("#") or re.match(r"\s*([-*]|\d+\.|#+) ", line)
        if starts_own:
            out.append(line)
        else:
            out[-1] = out[-1].rstrip() + " " + line.strip()
    t = html.escape("\n".join(out))
    t = re.sub(r"(?m)^#+ (.+)$", r'<span class="h">\1</span>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", t)
    return t


def deepest(root, labels):
    """atom index -> the most specific labelled unit that holds it."""
    owner = {}

    def visit(u):
        if u.id in labels:
            for i in u.atoms:
                owner[i] = u
        for c in u.children:
            visit(c)
    visit(root)
    return owner


def render(title, atoms, root, labels, swap, removed, guards, summary):
    """HTML for the review page. `guards` maps unit id -> list of (case id, short prompt)."""
    owner = deepest(root, labels)
    parts, i = [], 0
    while i < len(atoms):
        u = owner.get(i)
        j = i
        while j < len(atoms) and owner.get(j) is u:
            j += 1
        text = "".join(atoms[i:j])
        if u is None:
            parts.append(f'<div class="part">{md(text)}</div>')
        else:
            label, delta = labels[u.id]
            cls, words = STATE.get(label, ("kept", label))
            change = "" if delta is None else f" · score change {delta:+.2f}"
            chip = f'<span class="chip">{html.escape(words)}{change}</span>'
            cases = guards.get(u.id, [])
            shown = "; ".join(f"{html.escape(cid)} ({html.escape(p)})" for cid, p in cases[:3])
            more = f"; and {len(cases) - 3} more" if len(cases) > 3 else ""
            case_line = "" if not cases else f'<div class="cases">guarded by: {shown}{more}</div>'
            if label == "shorter works" and u.atoms and u.atoms[0] in swap:
                body = (f'<span class="old">{md(text.strip())}</span>'
                        f'<span class="new">{md(swap[u.atoms[0]].strip())}</span>')
            else:
                body = f'<span class="text">{md(text)}</span>'
            parts.append(f'<div class="part {cls}" data-unit="{u.id}" id="{u.id}">{body}{chip}{case_line}</div>')
        i = j
    legend = "".join(f'<span class="part {c}">{html.escape(w.split(":")[0])}</span>' for c, w in
                     [STATE["not needed"], STATE["shorter works"], STATE["needed"], STATE["untested"]])
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Review: {html.escape(title)}</title>"
            f"<style>{CSS}</style></head><body><h1>Proposed trim of {html.escape(title)}</h1>"
            f"<div class='summary'>{summary}</div><p class='legend'>{legend}</p>"
            "<p>Comment on any part to keep a cut out, push back on a wording, or ask why. Nothing is applied "
            "until you say which changes to take.</p>" + "".join(parts) + "</body></html>")
