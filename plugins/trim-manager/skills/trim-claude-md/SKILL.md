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
   - for the global file, `~/.claude/trim-manager/claude-md/cases.jsonl`. Keep it on
     this machine only, since it's personal.
5. **Weigh:** `weigh.py --doc <CLAUDE.md> --claude-md --cases <file> --out <scratch>/weigh-claude-md`.
   Start with `--plan`. A long file costs a lot to weigh, so report the estimate, then run with
   `--budget-usd`.
   - The run reads the variant as its project CLAUDE.md, in a fresh git folder.
   - For a repo's CLAUDE.md, add `--fixture-repo <repo>` so its rules meet the files they talk about.
   - **Run it fairly** (tools allowed, sandboxed, every version on every test): see
     `/trim-manager:ab-test-instructions`, which also says what to apply and what to ask.
6. **Report and diff,** as in `/trim-manager:weigh-sentences`. A global CLAUDE.md change is
   shared state: the person decides.
7. **Review on a page.** The run writes `review.html` next to the report: the
   file as it is, each proposed cut struck through, each shorter wording under its original, and
   every part with its label, score change and the cases guarding it. Each part is its own element,
   so you can point at that part. Open it in a browser:

   ```
   python3 -m webbrowser "file://<absolute path of out>/review.html"
   ```

   The page quotes the file word for word, so never publish it, including to a pull request on a
   public repo. The person says which changes go in, naming the part each remark is about.

A rule that fails its tests even with the file present is never cut as "does nothing"; see
`/trim-manager:ab-test-instructions` section 4.

Rules about secrets, privacy and held text are protected and never cut.

## Cutting vs. moving to a page

A cut removes words that change nothing. Much of what is left is story and examples that matter
only now and then. To move those out of CLAUDE.md onto a page per rule, keeping one line in the
file, do it by hand and test it with this plugin's runner:

1. Write the new version beside the old: each rule's story and examples on its own page
   (`rules/<name>.md`), and one line in the file that says when the rule applies, what to do, every
   condition a reviewer would check, and where the page is.
2. Run the rules' tests on the old file and on the new one, giving the new one its pages with
   `--extra-files`:
   `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py run --cases <file> --claude-md <new CLAUDE.md> --extra-files <folder that holds rules/> --out <dir>`.
3. A rule whose tests drop keeps its full text. `/trim-manager:ab-test-instructions` says how to
   run and read the comparison.

## Scripts — when to use each

| script | what it does | when | command |
|---|---|---|---|
| `scripts/origin_cases.py list` | each section, and whether it has a dated origin story | first | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/trim-claude-md/scripts/origin_cases.py list --doc <CLAUDE.md>` |
| `scripts/origin_cases.py prepare` | batches for the case-writer from those stories | to build cases | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/trim-claude-md/scripts/origin_cases.py prepare --doc <CLAUDE.md> --out-dir <scratch>/batches-claude-md` |
| `scripts/origin_cases.py selftest` | its tests | after changing it | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/trim-claude-md/scripts/origin_cases.py selftest` |

Merging, judging and weighing use the scripts of `write-evals` and `weigh-sentences`.
