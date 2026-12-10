#!/usr/bin/env python3
"""Find which parts of a SKILL.md or CLAUDE.md can go without the tests noticing, cutting in
batches (hierarchical delta debugging) rather than one sentence at a time.

    weigh.py --doc PATH --cases cases.jsonl --out DIR
             [--skill-dir DIR | --plugin-dir DIR]   (the doc is the skill's SKILL.md, inside that folder)
             [--fixture-repo REPO]                  (run inside throwaway checkouts of the repo the skill serves)
             [--claude-md]                          (the doc is a CLAUDE.md, run as the project's CLAUDE.md)
             [--runs 2] [--confirm-runs 3] [--min-margin 0.10] [--model opus] [--budget-usd 50]
             [--plan]                               (print the run count and cost estimate, run nothing)
             [--prove]                              (run each case with and without the body once; mark which bite)

Steps (see docs/plan.md, "Batching the cuts"):
 1. Run the original twice: the gap between the two is the noise; the margin is the larger of it
    and --min-margin.
 2. Run with the whole body cut (frontmatter kept). Cases that still pass test nothing in the
    document and are left out of screening.
 3. Walk the document's units from the top. Try cutting a unit together with the cuts kept so
    far. If the score holds within the margin, keep the cut. If not, try its children; a unit with
    no children that fails is "needed". Protected units are never cut; their children are tried.
 4. Run all kept cuts together, held-back cases included, at --confirm-runs. If that fails, give
    back cuts newest-first in halves until it passes.

Labels: needed · not needed (a case protects text in it, and still passed without it) ·
untested (no case protects it; reported, never cut) · protected · can't tell (runs errored).
Writes report.md, trimmed.md and trimmed.diff to --out. Never touches --doc itself.
"""
import argparse
import difflib
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_eval  # noqa: E402
import review_page as RP
import reword as rw
import units as U  # noqa: E402

COST_PER_RUN = {"opus": 0.30, "sonnet": 0.12, "haiku": 0.04}


def bites(with_runs, without_runs, margin):
    """A case depends on the file only when the drop repeats: every run with the file scores above every
    run without it, and the means differ by at least the margin. None when either side has no scored run."""
    if not with_runs or not without_runs:
        return None
    gap = sum(with_runs) / len(with_runs) - sum(without_runs) / len(without_runs)
    return min(with_runs) > max(without_runs) and gap >= margin


def all_failed(rows):
    """True when no run produced an answer: every one errored or lost its judge. A run the judge called
    'unclear' did answer ("can't tell"), so it doesn't count as failed."""
    def failed(r):
        return r["score"] is None and not any(c.get("verdict") == "unclear" for c in r.get("checks", []))
    return bool(rows) and all(failed(r) for r in rows)


class Weigher:
    def __init__(self, a):
        self.a = a
        self.out = Path(a.out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.text = Path(a.doc).read_text(encoding="utf-8")
        self.atoms, self.root = U.parse(self.text)
        self.check_snapshot()
        self.cases = [json.loads(l) for l in Path(a.cases).read_text(encoding="utf-8").splitlines() if l.strip()]
        self.labels = {}
        self.runs_spent = 0
        self.fires = [0, 0]
        self.cost = 0.0

    def check_snapshot(self):
        """Keep a copy of the file this folder weighs. If the file has changed since, the cached runs no
        longer match it: stop, unless the person says to go on (then every version runs again)."""
        self.out.mkdir(parents=True, exist_ok=True)
        snap = self.out / "doc.snapshot"
        if snap.exists() and snap.read_text(encoding="utf-8") != self.text:
            old, new = snap.read_text(encoding="utf-8").splitlines(), self.text.splitlines()
            changed = sum(1 for l in difflib.unified_diff(old, new, lineterm="") if l[:1] in "+-") - 2
            print(f"ev=doc_changed doc={self.a.doc} lines_changed={changed} out={self.out}", file=sys.stderr)
            if not self.a.doc_changed_ok:
                raise SystemExit(f"{self.a.doc} changed since this folder last weighed it ({changed} lines differ), so no "
                                 f"cached run matches and everything would run, and be paid for, again. Use a new --out "
                                 f"folder for the new version, or --doc-changed-ok to reuse this one anyway. The version "
                                 f"weighed before is in {snap}.")
        snap.write_text(self.text, encoding="utf-8")

    # ---- running one version --------------------------------------------------------------
    def variant_dir(self, removed, swap=None):
        """Materialise a version of the doc with `removed` atoms cut (and `swap` atoms reworded); return run_eval arguments."""
        body = U.render(self.atoms, removed, swap)
        key = hashlib.sha256(body.encode()).hexdigest()[:12]
        vdir = self.out / "variants" / key
        args = []
        if self.a.claude_md:
            vdir.mkdir(parents=True, exist_ok=True)
            (vdir / "CLAUDE.md").write_text(body, encoding="utf-8")
            args += ["--claude-md", str(vdir / "CLAUDE.md")]
            if self.a.skill_dir:
                args += ["--skill-dir", self.a.skill_dir]
            if self.a.plugin_dir:
                args += ["--plugin-dir", self.a.plugin_dir]
        else:
            src = Path(self.a.skill_dir or self.a.plugin_dir)
            rel = Path(self.a.doc).resolve().relative_to(src.resolve())
            dst = vdir / src.name
            if not dst.exists():
                shutil.copytree(src, dst)
                (dst / rel).write_text(body, encoding="utf-8")
            args += ["--skill-dir" if self.a.skill_dir else "--plugin-dir", str(dst)]
        if self.a.fixture_repo:
            args += ["--fixture-repo", self.a.fixture_repo]
        if self.a.allow_tools:
            args += ["--allow-tools", *self.a.allow_tools]
        if self.a.with_claude_md and not self.a.claude_md:
            args += ["--claude-md", self.a.with_claude_md]
        return key, args

    def score(self, removed, runs, cases, tag, held_back="exclude", swap=None):
        """Mean score and per-case scores of one version over `cases` (a list of case dicts)."""
        key, vargs = self.variant_dir(removed, swap)
        cases_file = self.out / "cases" / f"{tag}-{key}-{len(cases)}.jsonl"
        cases_file.parent.mkdir(parents=True, exist_ok=True)
        cases_file.write_text("".join(json.dumps(c) + "\n" for c in cases))
        out = self.out / "runs" / f"{tag}-{key}"
        argv = ["run", "--cases", str(cases_file), "--out", str(out), "--runs", str(runs), "--model", self.a.model,
                "--concurrency", str(self.a.concurrency), "--cache-dir", str(self.out / ".cache"),
                "--budget-usd", str(max(0.0, self.a.budget_usd - self.cost)), "--held-back", held_back, *vargs]
        code = run_eval.main(argv)
        rows = [json.loads(l) for l in (out / "results.jsonl").read_text().splitlines()] if (out / "results.jsonl").exists() else []
        self.runs_spent += sum(1 for r in rows if not r["cached"])
        self.cost += sum(r["cost"] for r in rows)
        if all_failed(rows):
            log = (out / "run.log").read_text(encoding="utf-8") if (out / "run.log").exists() else ""
            first = next((l.split("error=", 1)[1] for l in log.splitlines() if "error=" in l and "error=none" not in l), "see run.log")
            print(f"ev=weigh_stopped reason=all_runs_failed tag={tag} runs={len(rows)} first_error={first[:200]!r}", file=sys.stderr)
            raise SystemExit(f"every run failed for {tag} ({len(rows)} runs); first error: {first[:300]}; log: {out / 'run.log'}")
        for r in rows:
            for c in r.get("checks", []):
                if c["kind"] == "fired" and c["pass"] is not None and tag.startswith(("base", "prove-with")):
                    self.fires[0] += bool(c["pass"]); self.fires[1] += 1
        if code == 4:
            raise SystemExit(f"budget reached after {self.runs_spent} runs (${self.cost:.2f}); partial results in {self.out}")
        per_case = {}
        for r in rows:
            if r["score"] is not None:
                per_case.setdefault(r["case"], []).append(r["score"])
        self.last_runs = per_case
        per_case = {c: sum(v) / len(v) for c, v in per_case.items()}
        return (sum(per_case.values()) / len(per_case) if per_case else None), per_case

    # ---- the steps ---------------------------------------------------------------------------
    def body_atoms(self):
        fm = {i for u in self.root.children if u.kind == "frontmatter" for i in u.atoms}
        return set(range(len(self.atoms))) - fm

    def unit_text(self, u):
        return "".join(self.atoms[i] for i in u.atoms)

    def headings_above(self, u):
        """The headings of every section that holds u (a case that names a rule's heading guards all of it)."""
        if not hasattr(self, "_above"):
            self._above = {}

            def down(node, heads):
                self._above[node.id] = heads
                here = heads + [node.label] if node.kind == "section" else heads
                for c in node.children:
                    down(c, here)
            down(self.root, [])
        return self._above.get(u.id, [])

    def guarded(self, u, cases):
        """The cases whose `protects` text sits inside this unit or names a heading above it: the only
        ones that can notice its cut."""
        text = self.unit_text(u) + "\n" + "\n".join(self.headings_above(u))
        return [c for c in cases if any(e.get("protects") and e["protects"].strip() in text for e in c["expect"])]

    def prove(self):
        """Run every case (held-back ones too) with the file and with its body cut, and mark the ones that
        bite: those that score lower without the body. Writes <out>/cases.proved.jsonl with "bites"."""
        a = self.a
        _, with_body = self.score(set(), a.runs, self.cases, "prove-with", held_back="include")
        with_runs = self.last_runs
        self.stop_if_rarely_fires()
        _, without = self.score(self.body_atoms(), a.runs, self.cases, "prove-without", held_back="include")
        without_runs = self.last_runs
        out, n_bite = [], 0
        for c in self.cases:
            w, wo = with_body.get(c["id"]), without.get(c["id"])
            c = dict(c, bites=bites(with_runs.get(c["id"], []), without_runs.get(c["id"], []), a.min_margin),
                     score_with=w, score_without=wo, runs_with=with_runs.get(c["id"], []), runs_without=without_runs.get(c["id"], []))
            n_bite += bool(c["bites"])
            out.append(c)
        (self.out / "cases.proved.jsonl").write_text("".join(json.dumps(c) + "\n" for c in out), encoding="utf-8")
        print(f"ev=prove_done cases={len(out)} bite={n_bite} runs={self.runs_spent} cost={self.cost:.2f} out={self.out / 'cases.proved.jsonl'}", file=sys.stderr)
        return 0

    def run(self):
        a = self.a
        screen = [c for c in self.cases if not c.get("held_back")]
        held = [c for c in self.cases if c.get("held_back")]
        m1, per1 = self.score(set(), a.runs, screen, "base1")
        m2, per2 = self.score(set(), a.runs, [dict(c, _repeat=2) for c in screen], "base2")
        self.stop_if_rarely_fires()
        if m1 is None or m2 is None:
            raise SystemExit("the original produced no scored runs; check run.log under runs/")
        self.base_case = {c: (per1[c] + per2.get(c, per1[c])) / 2 for c in per1}
        self.base = sum(self.base_case.values()) / len(self.base_case)
        self.margin = max(a.min_margin, abs(m1 - m2))
        _, per_empty = self.score(self.body_atoms(), a.runs, screen, "empty")
        self.dead = sorted(c for c, s in per_empty.items() if s >= self.base_case.get(c, 0) - self.margin)
        live = [c for c in screen if c["id"] not in self.dead]
        self.live = live
        if not live:
            self.write_nothing_tested(per_empty)
            raise SystemExit(5)
        if len(live) < a.min_live_cases:
            self.write_nothing_tested(per_empty, too_few=len(live))
            raise SystemExit(5)

        kept, cut_units = set(), []
        queue = [u for u in self.root.children if u.kind != "frontmatter"]
        while queue:
            u = queue.pop(0)
            if u.protected:
                self.labels[u.id] = ("protected", None)
                queue = u.children + queue
                continue
            guards = self.guarded(u, live)
            if not guards:
                self.labels[u.id] = ("untested", None)
                continue
            m, _ = self.score(kept | set(u.atoms), a.runs, guards, "screen")
            if m is None:
                self.labels[u.id] = ("can't tell", None)
                continue
            base = sum(self.base_case.get(c["id"], 0) for c in guards) / len(guards)
            if m >= base - self.margin:
                kept |= set(u.atoms)
                cut_units.append(u)
                self.labels[u.id] = ("not needed", m - base)
            elif u.children:
                self.labels[u.id] = ("split", m - base)
                queue = u.children + queue
            else:
                self.labels[u.id] = ("needed", m - base)

        final = set()
        while cut_units:
            final = set().union(*(set(u.atoms) for u in cut_units))
            check = {c["id"]: c for u in cut_units for c in self.guarded(u, live)}
            check.update({c["id"]: c for c in held})
            check = list(check.values())
            m_orig, _ = self.score(set(), a.confirm_runs, check, "confirm-orig", held_back="include")
            m_cut, _ = self.score(final, a.confirm_runs, check, "confirm", held_back="include")
            if m_cut is not None and m_orig is not None and m_cut >= m_orig - self.margin:
                break
            give_back = cut_units[len(cut_units) // 2:] if len(cut_units) > 1 else cut_units
            for u in give_back:
                self.labels[u.id] = ("needed (only together)", self.labels[u.id][1])
            cut_units = cut_units[:len(cut_units) // 2] if len(cut_units) > 1 else []
            final = set()
        swap = self.reword(final, live, held) if a.reword else {}
        self.write(final, swap)

    def stop_if_rarely_fires(self):
        """The body is read only when the skill fires. If it fires in under --min-fire-rate of the runs that
        should fire it, no cut can be weighed: the trigger (the description) is the part to work on first."""
        fired, should = self.fires
        if not should or fired / should >= self.a.min_fire_rate:
            return
        lines = [f"# {Path(self.a.doc).name} fires too rarely to weigh ({fired} of {should} runs that should fire it)", "",
                 "Its body is read only when it fires, so cutting the body can't change most runs. Work on the trigger",
                 "first: the frontmatter description, tested on should-fire and near-miss prompts. Then weigh the body.", "",
                 f"- Fresh runs: {self.runs_spent}, cost about ${self.cost:.2f}"]
        (self.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"ev=weigh_stopped reason=rarely_fires fired={fired} should={should} runs={self.runs_spent} cost={self.cost:.2f} report={self.out / 'report.md'}", file=sys.stderr)
        raise SystemExit(5)

    def write_nothing_tested(self, per_empty, too_few=0):
        """Every case (or all but a few) scores as well with the whole body cut: say so, with the evidence, and stop."""
        head = (f"# Too few cases reach {Path(self.a.doc).name} to weigh it ({too_few} of {len(self.base_case)}; need {self.a.min_live_cases})"
                if too_few else f"# Nothing in {Path(self.a.doc).name} is tested by this test set")
        lines = [head, "",
                 "The cases that scored as well with the whole body cut (frontmatter kept) as with it test nothing in it."
                 if too_few else "Every screening case scored as well with the whole body cut (frontmatter kept) as with it.",
                 "Either the body adds nothing on top of what the run already has (for a repo skill, the repo's",
                 "own CLAUDE.md), or the cases don't reach what the body says. Weighing parts of it would prove nothing.", "",
                 f"- Fresh runs: {self.runs_spent}, cost about ${self.cost:.2f}", "",
                 "| case | with the body | body cut |", "|---|---|---|"]
        for c, s in sorted(self.base_case.items()):
            lines.append(f"| {c} | {s:.2f} | {per_empty.get(c, float('nan')):.2f} |")
        (self.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"ev=weigh_stopped reason={'too_few_cases' if too_few else 'nothing_tested'} live={too_few} cases={len(self.base_case)} runs={self.runs_spent} cost={self.cost:.2f} report={self.out / 'report.md'}", file=sys.stderr)

    def reword(self, final, live, held):
        """For each part that tested as needed, try a shorter wording on its own cases; keep the ones
        that hold, then check them all together with the cuts. Returns {atom index: new text}."""
        a, swaps, removed, tried = self.a, {}, set(final), []
        for u in U.walk(self.root):
            if self.labels.get(u.id, ("",))[0] != "needed" or u.kind not in ("block", "item", "sentence"):
                continue
            text = "".join(self.atoms[i] for i in u.atoms)
            core = text.strip()
            parent = next((p for p in U.walk(self.root) if u in p.children), None)
            context = "".join(self.atoms[i] for i in parent.atoms) if parent else core
            short, cost = rw.shorten(core, context[:4000], a.reword_model, str(self.out / ".cache"))
            self.cost += cost
            if not short:
                continue
            lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
            swap = {u.atoms[0]: lead + short + tail}
            extra = set(u.atoms[1:])
            guards = self.guarded(u, live)
            m, _ = self.score(final | removed | extra, a.runs, guards, "reword", swap={**swaps, **swap})
            base = sum(self.base_case.get(c["id"], 0) for c in guards) / len(guards)
            print(f"ev=reword unit={u.id} words_before={len(core.split())} words_after={len(short.split())} score={m} base={base:.2f}", file=sys.stderr)
            if m is not None and m >= base - self.margin:
                swaps.update(swap)
                removed |= extra
                tried.append(u)
                self.labels[u.id] = ("shorter works", m - base)
        if tried:
            check = {c["id"]: c for u in tried for c in self.guarded(u, live)}
            check.update({c["id"]: c for c in held})
            check = list(check.values())
            m_orig, _ = self.score(set(), a.confirm_runs, check, "confirm-orig", held_back="include")
            m_new, _ = self.score(final | removed, a.confirm_runs, check, "confirm-reword", held_back="include", swap=swaps)
            if m_new is None or m_orig is None or m_new < m_orig - self.margin:
                print(f"ev=reword_dropped reason=together_failed orig={m_orig} new={m_new}", file=sys.stderr)
                for u in tried:
                    self.labels[u.id] = ("needed", self.labels[u.id][1])
                return {}
        self.reword_removed = removed - set(final)
        return swaps

    def write(self, final, swap=None):
        swap = swap or {}
        final = set(final) | (getattr(self, "reword_removed", set()) if swap else set())
        trimmed = U.render(self.atoms, final, swap)
        (self.out / "trimmed.md").write_text(trimmed, encoding="utf-8")
        diff = "".join(difflib.unified_diff(self.text.splitlines(True), trimmed.splitlines(True), "original", "trimmed"))
        (self.out / "trimmed.diff").write_text(diff, encoding="utf-8")
        lines = [f"# What can go from {Path(self.a.doc).name}", "",
                 f"- Score of the original: {self.base:.2f} (margin {self.margin:.2f}, from two baseline runs)",
                 f"- Lines: {len(self.text.splitlines())} → {len(trimmed.splitlines())}",
                 f"- Cases that pass with the whole document cut (left out): {len(self.dead)}",
                 f"- Fresh runs: {self.runs_spent}, cost about ${self.cost:.2f}", "",
                 "| label | change | unit |", "|---|---|---|"]
        for u in U.walk(self.root):
            if u.id in self.labels:
                label, d = self.labels[u.id]
                lines.append(f"| {label} | {'' if d is None else f'{d:+.2f}'} | {u.kind}: {u.label.replace('|', '/')} |")
        if swap:
            lines += ["", "## Shorter wordings kept", ""]
            for u in U.walk(self.root):
                if self.labels.get(u.id, ("",))[0] == "shorter works":
                    old = "".join(self.atoms[i] for i in u.atoms).strip().replace("\n", " ")
                    lines += [f"- **Was:** {old}", f"  **Now:** {swap[u.atoms[0]].strip()}", ""]
        (self.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        live = getattr(self, "live", [])
        guards = {u.id: [(c["id"], c["prompt"][:80]) for c in self.guarded(u, live)] for u in U.walk(self.root) if u.id in self.labels}
        spent = (f"{self.runs_spent} new runs this time, about ${self.cost:.2f}." if self.runs_spent
                 else "Rebuilt from saved runs, at no new cost.")
        summary = (f"{len(self.text.splitlines())} → {len(trimmed.splitlines())} lines. The original scored {self.base:.2f} "
                   f"on its tests; a change within {self.margin:.2f} counts as noise. {spent}")
        (self.out / "review.html").write_text(RP.render(self.a.title or Path(self.a.doc).name, self.atoms, self.root, self.labels, swap,
                                                        final, guards, summary), encoding="utf-8")
        print(f"ev=weigh_done lines_before={len(self.text.splitlines())} lines_after={len(trimmed.splitlines())} runs={self.runs_spent} cost={self.cost:.2f} report={self.out / 'report.md'}", file=sys.stderr)


def estimate(a):
    """Runs and dollars, before anything runs: only cases that guard a unit are run when it is cut."""
    w = Weigher.__new__(Weigher)
    w.a, w.text = a, Path(a.doc).read_text(encoding="utf-8")
    w.atoms, w.root = U.parse(w.text)
    w.cases = [json.loads(l) for l in Path(a.cases).read_text().splitlines() if l.strip()]
    screen = [c for c in w.cases if not c.get("held_back")]
    held = [c for c in w.cases if c.get("held_back")]
    per = COST_PER_RUN.get(a.model, 0.30)
    units = [u for u in U.walk(w.root) if u.kind != "frontmatter" and not u.protected]
    guarded = {u.id: len(w.guarded(u, screen)) for u in units}
    top = []
    for u in U.walk(w.root):  # the first unprotected units from the top: what the first pass tries
        if u.kind == "frontmatter" or u.protected:
            continue
        if not any(u.atoms and set(u.atoms) <= set(t.atoms) for t in top):
            top.append(u)
    base = 3 * len(screen) * a.runs
    confirm = 2 * (sum(guarded[u.id] for u in top) + len(held)) * a.confirm_runs
    lo = base + sum(guarded[u.id] for u in top) * a.runs + confirm
    hi = base + sum(guarded.values()) * a.runs + confirm
    untested = sum(1 for u in top if not guarded[u.id])
    for name, runs in (("if most guarded parts can go", lo), ("if almost nothing can go", hi)):
        print(f"{name}: about {runs} runs, ${runs * per:.0f}")
    print(f"{len(screen)} screening cases, {len(held)} held back; {len(top)} top units, {untested} of them guarded by no case "
          f"(reported untested, never run); ~${per}/run on {a.model}")
    return 0


def main(argv=None):
    a = parse(argv)
    if isinstance(a, int):
        return a
    return go(a)


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--doc", required=True)
    p.add_argument("--cases", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--skill-dir")
    p.add_argument("--plugin-dir")
    p.add_argument("--claude-md", action="store_true")
    p.add_argument("--fixture-repo", help="run in throwaway checkouts of this repo (skills that need the repo's files)")
    p.add_argument("--with-claude-md", help="when weighing a skill, put this file in as the run's CLAUDE.md (an empty file shows what the skill does without the repo's own rules)")
    p.add_argument("--runs", type=int, default=2, help="runs per case while screening cuts (2-3 is enough; keep a cut only if it repeats)")
    p.add_argument("--confirm-runs", type=int, default=3, help="runs per case in the final check of all cuts together")
    p.add_argument("--min-margin", type=float, default=0.10)
    p.add_argument("--model", default="opus")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--budget-usd", type=float, default=50.0)
    p.add_argument("--allow-tools", nargs="*", help="tools the runs may use without asking, e.g. Edit Write (safe in a --fixture-repo checkout)")
    p.add_argument("--min-fire-rate", type=float, default=0.5, help="stop when the skill fires in fewer than this share of the runs that should fire it")
    p.add_argument("--min-live-cases", type=int, default=5, help="refuse to cut when fewer cases than this notice the whole body being cut")
    p.add_argument("--plan", action="store_true")
    p.add_argument("--title", help="the name the review page gives the file (default: its file name)")
    p.add_argument("--doc-changed-ok", action="store_true", help="reuse an --out folder even though the file changed since it was weighed there (everything runs again)")
    p.add_argument("--reword", action="store_true", help="after cutting, try a shorter wording of each needed part and keep it if its cases still pass")
    p.add_argument("--reword-model", default="sonnet", help="the model that proposes shorter wordings")
    p.add_argument("--prove", action="store_true", help="only check which cases bite (fail without the body); writes cases.proved.jsonl")
    a = p.parse_args(argv)
    a._p = p
    return a


def go(a):
    p = a._p
    if not a.claude_md and not (a.skill_dir or a.plugin_dir):
        p.error("a SKILL.md needs --skill-dir or --plugin-dir (the folder it lives in)")
    if a.plan:
        return estimate(a)
    if a.prove:
        return Weigher(a).prove()
    Weigher(a).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
