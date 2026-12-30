---
name: weigh-sentences
description: Test which sections, paragraphs, list items and sentences of a SKILL.md or CLAUDE.md change what Claude does, by cutting them in batches and running a test set with claude -p, then report each one as needed, not needed, untested, protected or can't tell, with a proposed trimmed copy and diff. Use when asked "is this sentence needed", "A/B test this rule", "which parts of this file actually matter", "weigh the sentences", or by trim-skill and trim-claude-md.
---

# Weigh sentences

The engine under `trim-skill` and `trim-claude-md`. It never edits the file it weighs.

```mermaid
flowchart TD
  A[original, run twice → score and noise margin] --> B[whole body cut → drop cases that still pass]
  B --> C[cut a section with the cuts kept so far]
  C -->|score holds| K[keep the cut]
  C -->|score drops| D[try its paragraphs / items / sentences]
  D --> C
  K --> E[all cuts together, held-back cases in, 3 runs]
  E -->|holds| P[report.md · trimmed.md · trimmed.diff]
  E -->|drops| G[give cuts back in halves] --> E
```

## Steps

1. **Check the judge first:** `run_eval.py check-judge`. Don't trust any verdict until it passes.
2. **See the cost:** `weigh.py … --plan` prints the run count and dollar range. A large run is
   reported to the person with its estimate, then started (no need to ask).
3. **Run it in the background** with `--budget-usd` set. It logs `ev=` lines to `runs/*/run.log`.
4. **Show the report:** lines before and after, every unit's label and score change, cost.
   "untested" units are a gap in the test set, not a cut. Say which ones, and suggest cases.
5. **Hand over the diff.** Applying it is the person's call, on a branch, in a PR.

## Labels

| label | means | in the trimmed copy? |
|---|---|---|
| needed | cutting it made the score drop beyond the noise | kept |
| needed (only together) | each cut passed alone, but not all at once | kept |
| not needed | a case that guards it still passed without it | **cut** |
| untested | cutting it changed nothing, but no case guards it | kept |
| protected | about secrets, privacy, held text, or the frontmatter | kept, never tried |
| can't tell | its runs errored | kept |

## Scripts — when to use each

| script | what it does | when | command |
|---|---|---|---|
| `scripts/weigh.py` | the whole batched cut, report and diff | to weigh a file | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/weigh.py --doc <SKILL.md or CLAUDE.md> --cases <cases.jsonl> --out <scratch>/weigh-<name> (--skill-dir <dir> \| --plugin-dir <dir> \| --claude-md) [--budget-usd 50] [--plan] [--prove] [--reword]` |
| `scripts/run_eval.py run` | one version against a test set, scored | a single A/B by hand | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py run --cases <file> --out <dir> [--skill-dir <dir>] [--claude-md <file>] [--runs 2]` |
| `scripts/review_page.py` | the review page (`review.html`): each part with its label, score change and guarding cases | not run by hand | written by `weigh.py` with the report |
| `scripts/reword.py` | asks a model for a shorter wording of one part (used by `weigh.py --reword`, which tests it) | not run by hand | imported by `weigh.py` |
| `scripts/run_eval.py check-judge` | the judge on known answers | before any real run, and after editing `judge-guide.md` | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py check-judge [--judge-model haiku]` |
| `scripts/run_eval.py check-reply` | scores a reply you wrote that keeps the rule (and its tool calls); exit 1 if the checks refuse it | before running a new case, and when a rule fails even with the file (is the check too strict?) | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py check-reply --cases <file> --case <id> --reply <txt> [--tools <json>]` |
| `scripts/run_eval.py selftest` | tests with a fake claude (no cost) | after changing any script here | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py selftest` |
| `scripts/eval_gate.py check` | runs a repo's own evals (`.claude/evals/<name>/`) on the staged instruction file and refuses the commit if they fail; about a minute and $3 for ten cases twice, free for text that ran before | from a repo's pre-commit target, never by hand on every edit | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/eval_gate.py check --repo <folder>` |

`judge-guide.md` holds the judging rules, and `judge-tests.jsonl` the known answers. Edit both
together: every judge mistake found becomes a new known answer.

## Shorter wording (`--reword`)

After the cuts, each part still labelled **needed** gets one proposed shorter wording (on
`--reword-model`, sonnet by default). Its own cases run on it at `--runs`. A wording that holds is
labelled **shorter works**. All kept wordings are then checked together with the cuts at
`--confirm-runs`; if that fails, every rewording is dropped and the parts stay as they were. The
report lists each kept wording as "Was / Now", and the diff includes them.
