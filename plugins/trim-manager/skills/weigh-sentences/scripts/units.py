"""Split a Markdown instruction file (SKILL.md or CLAUDE.md) into nested units that can be cut.

The file becomes a list of atoms whose texts, joined, give back the file byte for byte. A unit is
a set of atoms with a label and children:

    document
      └─ section   (a heading and everything under it, down to the next heading of its level or higher)
           ├─ section (a sub-heading)
           ├─ block   (a paragraph, a whole list, a table, a code block)
           │    └─ item / sentence (a list item with its indented lines; one sentence of a paragraph)

Never cut: the frontmatter, and any unit whose text matches PROTECTED (rules about secrets,
privacy, held text). A heading is cut only with its whole section.
"""
import re
from dataclasses import dataclass, field

PROTECTED = re.compile(r"secret|credential|token|password|privacy|private|held text|personal data|never (commit|publish|push)", re.I)
HEADING = re.compile(r"^(#{1,6})\s")
LIST_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s")
SENTENCE_END = re.compile(r"(?<=[.!?])(\s+)(?=[A-Z\"'(*`\[])")


@dataclass
class Unit:
    id: str
    kind: str
    atoms: list
    label: str
    children: list = field(default_factory=list)
    protected: bool = False


def _blocks(lines):
    """Group body lines into blocks: blank-line separated, but a fenced code block is one block."""
    blocks, cur, fence = [], [], False
    for ln in lines:
        if ln.lstrip().startswith("```"):
            fence = not fence
            cur.append(ln)
            continue
        if not fence and HEADING.match(ln):
            if cur:
                blocks.append(cur)
            blocks.append([ln])
            cur = []
            continue
        cur.append(ln)
        if not fence and ln.strip() == "":
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def parse(text):
    """(atoms, root unit). atoms: list of strings; ''.join(atoms) == text."""
    atoms, counter = [], [0]

    def add(s):
        atoms.append(s)
        return len(atoms) - 1

    def uid(kind):
        counter[0] += 1
        return f"{kind}{counter[0]}"

    lines = text.splitlines(keepends=True)
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    root = Unit("doc", "document", [], "whole document")
    if start:
        fm = add("".join(lines[:start]))
        root.children.append(Unit("frontmatter", "frontmatter", [fm], "frontmatter", protected=True))

    stack = [(0, root)]  # (heading level, unit)
    for block in _blocks(lines[start:]):
        body = "".join(block)
        h = HEADING.match(block[0]) if len(block) == 1 else None
        if h:
            level = len(h.group(1))
            while stack[-1][0] >= level:
                stack.pop()
            sec = Unit(uid("s"), "section", [add(body)], block[0].strip())
            stack[-1][1].children.append(sec)
            stack.append((level, sec))
            continue
        parent = stack[-1][1]
        first = block[0].lstrip()
        if body.strip() == "":
            add(body)  # blank lines: kept as text, never a unit of their own
            continue
        if first.startswith(("```", "|")):
            unit = Unit(uid("b"), "block", [add(body)], first.strip()[:60])
        elif LIST_ITEM.match(block[0]):
            unit = Unit(uid("b"), "block", [], first.strip()[:60])
            items, cur = [], []
            base = len(LIST_ITEM.match(block[0]).group(1))
            for ln in block:
                m = LIST_ITEM.match(ln)
                if m and len(m.group(1)) <= base and cur:
                    items.append(cur)
                    cur = []
                cur.append(ln)
            items.append(cur)
            for it in items:
                a = add("".join(it))
                unit.atoms.append(a)
                unit.children.append(Unit(uid("i"), "item", [a], it[0].strip()[:60]))
        else:
            unit = Unit(uid("b"), "block", [], first.strip()[:60])
            core = body.rstrip()
            tail = body[len(core):]  # the paragraph's own line breaks stay with the paragraph
            pieces = SENTENCE_END.split(core)
            sents = [pieces[i] + (pieces[i + 1] if i + 1 < len(pieces) else "") for i in range(0, len(pieces), 2)]
            for s in sents:
                a = add(s)
                unit.atoms.append(a)
                if len(sents) > 1:
                    unit.children.append(Unit(uid("t"), "sentence", [a], s.strip()[:60]))
            if tail:
                unit.atoms.append(add(tail))
        parent.children.append(unit)

    def fill(u):
        for c in u.children:
            fill(c)
            u.atoms = sorted(set(u.atoms) | set(c.atoms))
        u.protected = u.protected or bool(PROTECTED.search("".join(atoms[i] for i in u.atoms)))
        # a section whose own text is safe still holds protected children; cutting it whole would cut them
        if any(c.protected for c in u.children):
            u.protected = True
    fill(root)
    return atoms, root


def render(atoms, removed, swap=None):
    """The text with `removed` atoms cut and `swap` atoms ({index: new text}) replaced. A line the
    change touched loses any trailing spaces it was left with; untouched lines keep theirs (a
    Markdown hard break is two spaces)."""
    swap = swap or {}
    out = "".join(swap.get(i, a) for i, a in enumerate(atoms) if i not in removed)
    if not removed and not swap:
        return out
    before = set("".join(atoms).splitlines())
    return "".join(ln if ln.rstrip("\n") in before else ln.rstrip("\n").rstrip(" \t") + ("\n" if ln.endswith("\n") else "")
                   for ln in out.splitlines(keepends=True))


def walk(u):
    yield u
    for c in u.children:
        yield from walk(c)
