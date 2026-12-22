# Researcher A: what the research means for trim-manager

Sources and exact quotes: `researcher-a-sources.md` next to this file. Plan read:
the plugin's build plan of 2026-12-06, not shipped here.

## The short version

1. **Nobody publishes the whole thing we want.** Per-rule removal tests exist (one paper, one small
   tool). Tests built from past mistakes exist (hand-written). Nobody mines corrections out of
   Claude Code session logs and replays them as a real second message. That part is ours.
2. **The noise is bigger than the effects.** In the one real per-rule study, a task the agent
   "always" solves still flips about 1 time in 8 on a rerun, and the same no-rules setup scored 50%
   one week and 60% the next. Most single sentences will move the score less than that. So the tool
   needs a third answer, **"can't tell"**, and must say so often.
3. **Cutting is safe only when proven together.** Two sentences that say the same thing each look
   useless alone. Before any diff goes to the owner, run **all proposed cuts at once** and check that
   version holds.
4. **Reuse from skill-creator:** its `claude -p` stream reader and its trigger-tuning loop.
   **Don't reuse** its blind comparator as written: it is told ties should be rare, and "not needed"
   is a tie.
5. **Runs:** 3 per variant to screen, about 10 to confirm a cut, and a margin set by measuring the
   original against itself first, not picked in advance (details below).

```mermaid
flowchart TD
  A[mined cases] --> B[run original 2x3 times<br/>= noise check]
  A --> C[run with whole document removed]
  C -->|cases that pass anyway| X[drop: they can't show anything is needed]
  B --> D[screen each section, 3 runs]
  D -->|clearly worse| N[needed]
  D -->|within noise| E[split into sentences, screen again]
  E -->|looks removable| F[confirm: more runs, to about 10]
  F -->|still holds| G[joint run: all cuts at once, 10 runs]
  F -->|unclear| U[can't tell: keep]
  G -->|holds| P[proposed diff, PR]
  G -->|breaks| H[put cuts back one by one, largest first]
```

## What others do, and what we take

| who | what they do | take it? |
|---|---|---|
| arXiv 2604.11088 (AWS) | Removes each of 18 CLAUDE.md rules, likely one run per task on 35 tasks; >5-point drop = needed | Take the shape and the "keep only tasks that can move" idea. Don't take its threshold or polarity as rules (see below). |
| skill-creator `run_eval.py` / `run_loop.py` | Trigger test: does the description make Claude call the skill. 3 runs per query, 60/40 train/held-out split, best version picked on held-out | **Copy** (Apache 2.0, keep the notice) for a trigger check on the trimmed description. It never tests the skill body. |
| skill-creator `grader.md` | One expectation at a time, quote evidence, "burden of proof to pass is on the expectation", criticise weak tests | **Copy the rules into `judge-guide.md`.** |
| skill-creator `comparator.md` | Blind A vs B, own rubric on polish, "ties should be rare" | **Don't use for verdicts.** It is built to find a winner; we need to find a tie. |
| agentskills.io | Original vs old version, drop checks that pass in both | Take the "drop checks that pass without the skill" rule. |
| `claude plugin eval` | 3 runs default; a judge passes a check only on 2 of 3 votes; can continue a saved conversation | Take the 2-of-3 vote. |
| konomi-ablate | Leave-one-out with sign test, "INCONCLUSIVE, never DEAD", protected areas, joint run before certifying, same splitter for original | **Take all four ideas.** |
| instruction-evals | A case per past lesson, each with a `protects` field naming the rule it guards; ask the question as it came up, not as a quiz | **Take `protects`** and the advice on wording. |
| skill-retro | Finds skill calls in session logs (Skill tool, `<command-name>`, SKILL.md paths); redacts; every suggestion cites a session | Take its detection list and "cite the session". It has no correction detector. |
| evals-from-sessions | Session logs → tasks; human approves candidates; checks its checker (do-nothing must fail) | Take "check the checker" for our judge tests. |
| Anthropic (Boris Cherny, via a DEV post) | Delete the whole prompt, add lines back one by one | Use the "whole document removed" run as a filter (below). |

## Changes I'd make to the plan

**1. Fix two facts in the plan.**
- Row 1 of the "Who else does this" table: the paper has **no** same-length placeholder and reports
  no token counts. Its "any text helps" finding comes from random and shuffled rules scoring as well
  as hand-picked ones. The placeholder test is our idea; say so.
- The third reason for passing over `claude plugin eval` ("a correction cannot be a real second
  message") is not right: its `context.history_file` resumes a saved conversation and the case's
  prompt becomes the next turn. The other two reasons hold (it never loads a CLAUDE.md, and it
  compares with/without the plugin, not two versions), so the owner's choice of `claude -p` stands.
  Only the stated reason changes.

**2. Add a "whole document removed" run first.** Run every case with the skill (or the CLAUDE.md)
taken away entirely. Any check that still passes can't show that any sentence is needed, so drop it
from the trimming suite (agentskills.io says the same for checks that pass with and without). This is
cheap and real evidence, and it replaces part of the plan's "free first pass" with a measured one.

**3. Four labels, not three.**
- **needed**: the cut clearly makes things worse.
- **not needed**: confirmed with enough runs, and survived the joint run.
- **shorter works**: the reworded version is confirmed the same way as "not needed".
- **can't tell**: the change is inside the noise. The sentence stays. This will be the most common
  label at first, and that's honest.
- Plus **untested**: no case exercises the sentence. Never cut on silence. A rule with an origin story
  and no case gets one written from that story (the plan already has this seed) before it can be
  labelled.

**4. Tag each case with what it protects.** Each mined case names the section or sentence it guards
(instruction-evals' `protects`). A sentence's verdict is read off the cases that protect it, plus the
whole suite as a backstop. Without this, a 5-case drop in one place drowns in 40 untouched cases.

**5. Protected sentences.** Anything about secrets, held text, privacy, or pushing to shared state is
never auto-labelled "not needed" (konomi's protected areas). It can still be reported as "can't
tell"; a person decides.

**6. Joint run before any diff.** After the per-sentence pass, build one version with every proposed
cut removed and run it at full count. The paper found 2 of 5 rule pairs did not add up (one off by
23 points). If the joint version fails, put cuts back one at a time, the biggest first, until it
holds.

**7. Same splitter for the original.** Rebuild the original by joining its own split units, and use
that as the baseline, so a stray blank line from reassembly is never read as an effect.

**8. Don't cache the original across days.** The no-rules baseline in the paper moved 10 points
between experiments. Run the original in the same batch as its variants, interleaved, and cache it
only within that batch (the plan's step 4 caches by hash and model across runs; add the date).

**9. Judge.** Grade one expectation at a time against the trace (as planned), never "which of these
two is better". Pairwise judging is where order bias lives, and it is worst when the two answers are
close, which is every trim. Use 2 of 3 votes per judged check. Count "unclear" as not met, and report
how often it happens; a high unclear rate means the expectation is badly written. Prefer free checks
(skill fired, a regex, a tool was used) wherever they work: the ETH study found agents obeyed a file's
instructions (a named tool used 1.6 times a task versus almost never) even when the pass rate didn't
move, so behaviour checks see effects that pass/fail misses.

**10. Treat the polarity finding as a hint, not a rule.** "Don't X" rules helped and "do X" rules
hurt in that paper, but it was 3 rules against 4, on one benchmark, probably one run each, and it
disappears at a 10-point threshold. Use it only to order the queue: test generic "do X" sentences
("follow the code style", "handle edge cases") first, since they are the likeliest to cut. Anthropic's
own guidance points the same way (avoid stating the obvious; examples narrow the model).

## Runs per variant and the margin

**Why a fixed margin is the wrong starting point.** With 8 cases × 3 checks × 3 runs = 72 pass/fail
results per version, one flipped result moves the score about 1.4 points, and the random spread
between two runs of the *same* document is roughly ±12 points (95% range, assuming about 85% of checks
pass). At 3 runs, a drop of 5 points or more shows up by pure chance about 1 time in 5, so a
5-point margin would mark many harmless cuts "needed", and a "within 5 points" result proves little.

So:

1. **Measure the noise first (an "A/A test": the same version run twice).** Run the original twice
   at the screening count. The difference between the two copies is pure noise. Set the screening
   margin to the larger of 10 points or that observed gap. Repeat this check whenever the model
   changes. The plan's "same input, same answer" test becomes this step.
2. **Screen at 3 runs** (what skill-creator, `plugin eval` and the plan all default to). This only
   sorts units into "clearly needed" and "maybe removable".
   - A drop beyond the margin, with losses clearly outnumbering gains in a sign test (count the checks
     that went pass→fail and fail→pass; if the first number doesn't clearly beat a coin flip, it's
     not a finding), is **needed**.
3. **Confirm at about 10 runs** for anything heading towards "not needed" or "shorter works". At 10
   runs (240 results for the suite above), the 95% upper bound on a hidden drop is about 5 points.
   Label "not needed" only if the drop's upper bound is under the margin; otherwise **can't tell**.
   (This is a "non-inferiority" check: proving the new version is no worse than the old by more than
   the margin, which needs more runs than proving a difference.) The 9-run figure from the 60,000-run
   randomness study (2-point effects on a large benchmark) is the same order of magnitude.
4. **Joint run at 10 runs** with the same rule.
5. **Never cut on fewer than 3 cases** that protect the sentence.

Rough cost for one 40-sentence skill with 8 sections, 8 cases: noise check 2×24 runs, document-removed
24, sections 8×24 = 192, perhaps 10 sentences in moving sections at 24 each = 240, confirmations
maybe 8×56 = 450, joint run 80. About 1,000 runs. At the paper's ~$0.40 a run (long SWE-bench tasks;
skill tasks are likely cheaper) that is up to ~$400; print the estimate first, as planned. If that is
too much, the lever is fewer sentences reaching confirmation, not fewer runs per confirmation.

## Open risks

- **Coverage.** A sentence can look useless because no mined case hits the situation it guards
  (konomi says this outright). "Not needed" only ever means "not needed for these cases". The report
  must list the cases each verdict rests on.
- **Corrections may be rare or vague.** No public tool detects corrections; ours is guesswork until
  step 3 of the build counts how many invocations have one. If few do, most cases will be "did the
  skill do its basic job", which rarely shows any single sentence matters.
- **Replaying a correction isn't the same session.** A mined correction was a reply to what Claude did
  *then*. Replayed after a different first answer, it may not fit. The judge should check the
  expectation, not whether the reply makes sense.
- **Judge drift.** A judge change can move scores more than a sentence does. Pin the judge model and
  the guide's version in every result line, and rerun the judge's own known-answer tests whenever
  either changes.
- **Model drift.** Results hold for one model. Anthropic cut 80% of its own prompt for the newer
  models; a sentence needed today may not be next release, and the reverse.
- **Held text.** Mined cases can contain text that must not leave the repo. The
  plan's paraphrasing case writer covers it; add a check that fails loud if a case file contains a
  long verbatim run from a transcript.
- **Cost of `--resume` cases.** Two-turn cases cost about double; keep them for corrections only.
- **Secrets in transcripts.** skill-retro redacts and evals-from-sessions runs gitleaks before
  anything else; do the same before a batch agent sees a transcript.
