---
name: write-evals
description: Turn the real uses of one skill (found by mine-skill-cases) into a checked-in test set, cases.jsonl, where each case is a paraphrased request plus what must happen (the skill fires or not, text that must or must not appear, a sentence a judge checks), with every past correction turned into a check. Tops up thin skills with made-up should-fire and shouldn't-fire cases. Use when asked to "write tests for skill X", "turn my sessions into evals", "build the eval set", or before trimming a skill.
---

# Write evals

```mermaid
flowchart LR
  U[uses.jsonl<br/>raw, scratch only] -->|prepare| B[batch files]
  B -->|case-writer agent, one per batch| A[answers: paraphrased cases]
  A -->|merge: checks shape,<br/>refuses copied words| C[".claude/data/trim-manager/&lt;skill&gt;/cases.jsonl<br/>checked in"]
```

## Steps

1. Have `uses.jsonl` from `/trim-manager:mine-skill-cases`. For a skill used across repos, give `read` one `--project-dir` per repo.
2. `prepare` for the skill. It finds the skill's SKILL.md from the uses (or pass `--skill-md`)
   and spreads the top-up (`--min-cases`, default 15) across batches.
3. Start one `trim-manager:case-writer` agent per batch file, all in one message, so they run at once.
4. `merge` into the repo's `.claude/data/trim-manager/<skill>/cases.jsonl`. Exit 1 means some cases
   were refused (copied words, bad shape). The log line says which batch and why. Re-run that batch's
   agent, then merge again. Merging is safe to repeat.
5. **Prove them:** `weigh.py --prove` (from `weigh-sentences`) runs each case once with the
   skill and once with its body cut. It writes `cases.proved.jsonl` with `bites` per case. Drop the
   ones that don't bite (`write_evals.py keep-biting`), then `prepare` again with `--cases` so
   the agents make up only the shortfall, merge, and prove again. Keep going until at least 5 screening cases bite: `weigh.py` won't cut
   with fewer.
6. Report: cases per source, corrections turned into checks, and every SKILL.md line no case
   protects (those can't be judged by trimming; they come out "untested").

## The case format

Spelled out at the top of `scripts/write_evals.py`. In short, each case has a `prompt`, optional
`follow_ups`, optional `files`, and `expect`. An expectation's kind is one of: `fired`,
`not_fired`, `contains`, `not_contains`, `ran`, `not_ran`, `judged`.

What makes a test able to show a difference between two versions, and how to run the comparison
fairly, is `/trim-manager:ab-test-instructions`; the rules below are the test-writing half of it.

**Give the test its setting.** Each run starts in an empty folder. If the prompt mentions a list, a
log, a script or a page, put it in `files` (`{"docs/backlog.md": "- …"}`, paths inside the run
folder, made-up content). Otherwise Claude rightly stops to ask where it is, and the rule never
gets tested. A prompt that needs a browser, a running service or a second app tests something a
single run can't show: ask for the part it can, or say the rule needs a hook instead. Keep it in
the folder: a prompt about "my Mac" (a background task, a login item) should ask for the files in a
project folder, since runs are sandboxed to it.

**Check the file before running it:** `write_evals.py check --cases <file>` refuses a case that
breaks the format (a missing `source`, a `from` outside trigger / correction / expectation, a file
path that leaves the run folder) and warns about a prompt the run folder can't hold. The runner
runs the same check first and refuses to spend anything on a file that fails it. Cases written by
hand or by an ad-hoc agent need it most: 32 of ours had drifted from the format unnoticed.

**Prove each new check accepts a good answer** before paying for runs: write a reply that keeps
the rule and run `run_eval.py check-reply` on it (see weigh-sentences' script table).

**Don't fight the rule in the prompt, and don't over-check.** A prompt that asks for the opposite
of the rule tests whether Claude obeys the person over the file, not the rule. An expectation that
names details the rule doesn't (a folder, an exact wording) fails runs that kept the rule. About one case in four is `held_back` for the final check.

## Scripts — when to use each

| script | what it does | when | command |
|---|---|---|---|
| `write_evals.py prepare` | splits one skill's uses into batch files for the agents | after mining | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/write-evals/scripts/write_evals.py prepare --uses <scratch>/uses.jsonl --skill NAME --out-dir <scratch>/batches` |
| `write_evals.py merge` | checks the agents' answers and adds them to the test set | after the agents finish | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/write-evals/scripts/write_evals.py merge --batches <scratch>/batches --cases .claude/data/trim-manager/NAME/cases.jsonl` |
| `write_evals.py keep-biting` | keeps only the cases `weigh.py --prove` showed fail without the body | after proving | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/write-evals/scripts/write_evals.py keep-biting --cases <cases.jsonl> --proved <weigh out>/cases.proved.jsonl` |
| `write_evals.py check` | checks a test set's shape | after a hand edit | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/write-evals/scripts/write_evals.py check --cases <file>` |
| `write_evals.py selftest` | its tests | after changing it | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/write-evals/scripts/write_evals.py selftest` |
