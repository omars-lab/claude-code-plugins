---
name: trim-claude-md
description: Trim a CLAUDE.md (a repo's or the global ~/.claude/CLAUDE.md) to the rules and sentences that change what Claude does - build tests from each rule's origin story and from past sessions, then weigh every section and sentence with claude -p runs, and hand back a report and a proposed diff. Use when asked to "trim my CLAUDE.md", "which rules actually matter", "condense the tenets", "minimise the wording with the same effect", or "A/B test each sentence of CLAUDE.md".
---

# Trim a CLAUDE.md

```mermaid
flowchart LR
  O[origin_cases.py prepare<br/>rules with a dated story] --> A[case-writer agents]
  S[mined sessions,<br/>corrections] --> A
  A --> M[write_evals.py merge<br/>cases.jsonl] --> J[check-judge] --> W["weigh.py --claude-md --plan, then run"] --> R[report + diff]
```

1. **List the rules:** `origin_cases.py list`. Rules marked `none` have no story, so only mined
   sessions can test them. Say so in the report.
2. **Cases from stories:** `origin_cases.py prepare`, one `trim-manager:case-writer` per batch,
   then `write_evals.py merge`.
3. **Cases from sessions:** corrections that quote or break a rule. Run
   `/trim-manager:mine-skill-cases` and `/trim-manager:write-evals` across the repos, and merge
   into the same cases file.
4. **Where the cases live:**
   - for a repo's CLAUDE.md, `<repo>/.claude/data/trim-manager/claude-md/cases.jsonl`, checked in;
   - for the global file, `~/.claude/trim-manager/claude-md/cases.jsonl`. It's on this laptop
     only, since it's personal.
5. **Weigh:** `weigh.py --doc <CLAUDE.md> --claude-md --cases <file> --out <scratch>/weigh-claude-md`.
   Start with `--plan`. A 492-line file is large, so report the estimate, then run with
   `--budget-usd`.
   - The run reads the variant as its project CLAUDE.md, in a fresh git folder.
   - For a repo's CLAUDE.md, add `--fixture-repo <repo>` so its rules meet the files they talk about.
   - **Run it fairly** (tools allowed, sandboxed, every version on every test): see
     `/trim-manager:ab-test-instructions`, which also says what to apply and what to ask.
6. **Report and diff,** as in `/trim-manager:weigh-sentences`. A global CLAUDE.md change is
   shared state: the person decides.
7. **Review on a page you can comment on.** The run writes `review.html` next to the report: the
   file as it is, each proposed cut struck through, each shorter wording under its original, and
   every part with its label, score change and the cases guarding it. Each part is its own element,
   so a comment lands on that part. Copy it into the local-only trim repo and serve it with page
   comments (development-manager's page-comments tool, switched on there once with `--root reviews`):

   ```
   mkdir -p ~/.claude/trim-manager/reviews/<name> && cp <out>/review.html ~/.claude/trim-manager/reviews/<name>/index.html
   ~/.claude/trim-manager/.page-comments/run serve --root reviews --port 8767
   ```

   Then open `http://127.0.0.1:8767/<name>/`. The trim repo has no remote on purpose: the page
   quotes the file word for word, so never publish it, including to a pull request on a public repo.
   The person's comments decide which changes go in.

A rule that fails its tests even with the file present is never cut as "does nothing"; see
`/trim-manager:ab-test-instructions` section 4.

Rules about secrets, privacy and held text are protected and never cut.

## Cutting vs. moving to a page

A cut removes words that change nothing. Much of what is left is story and examples that matter
only now and then. To move those out of CLAUDE.md onto a page per rule, keeping one line in the
file, use `/tenet-manager:split-tenets`; its `rule_diff.py` builds the rule-by-rule review page
(now vs one line, with each rule's scores) into the same review hub, for a SKILL.md as well. It builds the versions, and this plugin's runner tests
them. Its `what-stays-in-claude-md.md` says what a one-line rule must keep, from the tests.

## Scripts — when to use each

| script | what it does | when | command |
|---|---|---|---|
| `scripts/origin_cases.py list` | each section, and whether it has a dated origin story | first | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/trim-claude-md/scripts/origin_cases.py list --doc <CLAUDE.md>` |
| `scripts/origin_cases.py prepare` | batches for the case-writer from those stories | to build cases | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/trim-claude-md/scripts/origin_cases.py prepare --doc <CLAUDE.md> --out-dir <scratch>/batches-claude-md` |
| `scripts/origin_cases.py selftest` | its tests | after changing it | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/trim-claude-md/scripts/origin_cases.py selftest` |

Merging, judging and weighing use the scripts of `write-evals` and `weigh-sentences`.
