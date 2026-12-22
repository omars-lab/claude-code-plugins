# Researcher B: what the research means for trim-manager

Sources and quotes are in `researcher-b-sources.md`. This page says what to build differently
from the plugin's build plan, which is not shipped here.

**Terms:**
- **Leave-one-out**: remove one sentence, rerun, and see if the score moves.
- **Delta debugging**: remove big chunks first, then smaller ones, keeping any removal that still
  behaves.
- **Position bias**: a judge preferring whichever answer is shown first.
- **Power**: the chance a test notices a real effect of a given size.

## The short version

```mermaid
flowchart TD
  A[free first pass:<br/>/doctor prompt-audit + duplicate/obvious check] --> B[run the whole doc removed<br/>drop cases that still pass]
  B --> C{does any kept case<br/>exercise this sentence?}
  C -- no --> U[label: UNTESTED<br/>never 'not needed']
  C -- yes --> D[cut it, 3 runs on its cases]
  D -- clear break --> N[NEEDED]
  D -- looks the same --> E[confirm: 10 runs on its cases]
  E -- any 'never do X' slip<br/>or drop beyond noise --> N
  E -- holds --> F[candidate cut]
  F --> G[all candidate cuts together,<br/>full suite + held-back cases, more runs]
  G -- holds --> P[propose diff in PR]
  G -- drops --> H[put cuts back half at a time<br/>until it holds]
```

The plan's core shape is right, and the published work backs it. The places to change it:

1. **Fix the numbers for "not needed".** Three runs within a margin will call almost everything
   "not needed".
2. **Add a coverage check.** A sentence that no test case exercises is "untested", not "not needed".
3. **Finish with a combined confirmation run.** Cutting one sentence at a time misses pairs that
   cover for each other.
4. **Correct the claims about the arXiv paper and `claude plugin eval`.**
5. **Correct one CLI fact** (`--resume` with `--no-session-persistence`).

---

## What others already do (and what that tells us)

| Who | What they did | What we take |
|---|---|---|
| Guardrails Beat Guidance (arXiv 2604.11088) | Removed each of 18 CLAUDE.md-style rules in turn, on 35 tasks. 3 mattered, 4 hurt, 11 did nothing. All the helpful ones were "don't" rules. | One-at-a-time removal is the published method. Expect most sentences to come out "no effect". Even a 2,000-dollar study could only see effects of about 15 points. |
| ProCut (LinkedIn, EMNLP 2025) | Cut prompts into sentence or paragraph segments, scored each, dropped the weak ones. Production prompts shrank 73–84% with quality held. | The same idea, proven on real production prompts. Its cheap mode asks an LLM to rank segments and tests only 2–4 cut sets. That is our "free first pass" made into a measured step. |
| SkillReducer (arXiv 2603.29919) | Shrank 600 skills (descriptions −48%, bodies −39%), and quality went *up* 2.8%. | Cutting skills is expected to help, not only save tokens. Abstract only; method not checked. |
| promptmin (npm) | Shrinks a prompt by delta debugging, keeping any removal that **still fails** a test (it hunts the smallest failing prompt). Repeats each check (`3 of 3`, or `k of n`) and checks the final result again. Lets you mark text "keep". | Coarse to fine already has a standard algorithm. Ours flips the check: keep a removal that **still passes**. Copy its "keep" marker and its final re-check. |
| Snowflake, Langfuse | Turn thumbs-down and "user asked again" into test drafts. A similarity filter first, then one LLM call to confirm, then **a human reviews every draft**. | Our mining step, with two rules we lack: the user's correction defines the expected behaviour, never the agent's bad answer. And drafts are reviewed before use. |
| skill-retro; community mining skills | skill-retro reads Claude Code session logs, spots Skill calls and slash commands, and grades sessions on a rubric. It does not look for corrections. Community skills (not opened) flag "No", "Don't", "Stop", and one counts redo/revert after a skill as a correction. | Detecting skill calls is done, and phrase-based correction flags exist. What I did **not** see anywhere: corrections replayed as test cases against a trimmed version of the skill. That part looks new, but the skills were not opened, so the checker should confirm. |
| Anthropic eval guidance | "20-50 simple tasks drawn from real failures is a great start." Let the judge say "Unknown". Read transcripts. Grade the result, not the path. | Matches the plan. 5–10 cases per skill is below Anthropic's starting point. |
| Anthropic docs, CLAUDE.md | "target under 200 lines". `/doctor prompt-audit` already finds outdated, contradicting and dangling instructions. | The standard free first pass exists. Use it before building our own (house rule: standard practice first). |

---

## Changes to the plan

### 1. The arXiv paper did not use a same-length placeholder

The plan says the paper "separates the effect of having any text there from the effect of what the
rule says", and we should "test a placeholder of the same length".

The paper compared random, shuffled and off-topic rule files, and found random rules scored the same
as curated ones. That finding is about whole files: "rules help primarily through context priming".
It never put neutral text of the same length in place of a single rule.

A placeholder is still worth doing, but it is **our idea, not the paper's.** Also:
- The paper's own authors say no single rule's result survives correction for testing 18 at once.
- Our per-sentence verdicts will be noisier still.

### 2. `claude plugin eval` reasons: one holds, two are weaker than stated

- "Never reads a CLAUDE.md": **true.** The docs say no user or project CLAUDE.md loads. This alone
  justifies `claude -p` for `trim-claude-md`.
- "Never two versions of one skill": the built-in difference is only with vs without the plugin. But
  you can run the suite twice against two folders with `--ablation none` and compare the JSON. That
  should work, but it is clumsy. It is **inferred from the docs, not tried**, so add it to the build
  step 1 experiments.
- "A correction cannot be a real second message": `context.history_file` resumes a recorded
  transcript, and the case prompt becomes the next turn. The real objection is that the history file
  would be a raw transcript, which can hold held text.

Worth borrowing from it:
- the judge votes 3 times and needs 2 of 3;
- the advice "suspect the judge before the plugin";
- grade long output with a regex, not a judge.

### 3. CLI facts from `claude --help` (v2.1.337)

- `--no-session-persistence` sessions "can't be resumed". So the follow-up turn needs a saved
  session, deleted after the run. Build step 1 already suspects this; it is now confirmed by the help
  text.
- The CLI has a per-run cap, `--max-budget-usd`. The plan's `--max-cost-usd` is our own script's
  total cap, which is fine. Pass the per-run cap on each `claude -p` call as well, so one runaway
  run cannot eat the total.
- `--bare` turns off CLAUDE.md discovery, hooks and plugin sync. It is useful for skill-only runs. It
  needs an API key, not the subscription login, so check which one the owner uses. Add it to the
  build step 1 experiments too.

### 4. A correction usually becomes a first-turn expectation, not a replayed second turn

Replaying the correction as turn two tests whether Claude **recovers** once told. A trimmed skill is
supposed to **prevent** the mistake.

So the default should be: the correction becomes a "does not do X" check on the *first* reply. Replay
a second turn only when the behaviour being tested lives in that second turn, for example a skill
whose job is to handle a follow-up. This also removes most of the `--resume` work.

### 5. Coverage check before any verdict

**Run the suite once with the whole document removed.**
- A case that still passes cannot tell anything apart, so drop it for that document.
- agentskills.io says the same: "Remove or replace assertions that always pass in both
  configurations".
- The arXiv study kept only tasks that sometimes pass and sometimes fail with no rules.

**Map each sentence to the cases that touch it** (the case-writer agent can tag this).
- A sentence with no case gets **UNTESTED**, never "not needed".
- The report lists untested sentences as the place to mine or write more cases.
- This is the single biggest protection against a confident wrong cut.

### 6. Cutting a sentence needs more evidence than keeping it

How many runs is enough? **My own arithmetic**, not from a paper:
- "Zero failures in n runs" gives a 95% upper bound of 1 − 0.05^(1/n) on the failure rate. (A 95%
  upper bound is the worst failure rate the data can't yet rule out.)
- The noise band is ±1.96·√(2p(1−p)/N).
- The size needed is the usual one-sided test for showing a difference is below a margin, at 80%
  power.
- All of it treats runs as independent. Runs on the same case are not fully independent (cases
  differ in difficulty), so the real noise is somewhat larger.

Worked out for one case that is pass/fail on each run:

| Situation | What the numbers say |
|---|---|
| Variant passes 3 of 3 | The true failure rate could still be as high as **63%** (95% upper bound). |
| Variant passes 10 of 10 | Failure rate is at most about **26%**. |
| Variant passes 30 of 30 | At most about **10%**. |
| Two *identical* versions, case passes 70% of the time, 3 runs each | Their counts differ **65%** of the time by luck alone. |
| 10 cases × 3 runs per version, pass rate ~70–85% | A gap of roughly **±18 to ±23 points** is noise. Khatri's study at 45 runs per version could only see effects over 30 points. |
| Prove "drop is under 10 points" across the whole suite | Needs **~160–260 runs per version.** Not affordable per sentence. |

The "9 runs to see 2 points" figure (KTH paper) is for a 500-task benchmark. It does not apply to a
10-case suite.

So I recommend:
- **Screen at 3 runs.** If a case the sentence covers clearly breaks (for example 3/3 → 0/3, or any
  slip on a "never do X" check), label **needed** and stop. "Stop at the first answer that settles
  it."
- **Confirm a cut at 10 runs**, on the cases that exercise the sentence. Use only cases the original
  passes reliably (at least 9/10), so a drop is visible.
  - A cut passes only if the variant passes **10/10** on "never do X" checks.
  - It passes only if it stays inside the **measured** noise band on graded checks.
  - If the true pass rate had dropped to 75%, 10/10 would happen only about 6% of the time.
- **Set the margin by measurement, not by choice.** Run the original against itself (two batches of
  10) and use the spread you see as the margin. The plan's "same input, same answer" check does this.
  Make its output the margin, not only a test.
- **Run the original more than the variants**, for example 10 runs instead of 3. Every variant reuses
  it, so the extra cost is paid once.
- **Use "passes in all runs" (pass^k) for "never do X" checks, not a majority.** A rule that holds 2
  times in 3 is not holding. **pass^k** means the share of cases that passed in every one of k runs.
- **Say the size of what was ruled out.** Each "not needed" line reads something like "no drop
  bigger than about 25 points on cases 3, 7". It never reads "no effect".

Rough cost, to print before a large run: 3 runs per sentence to screen, 10 more only for the
survivors, times the cases that touch that sentence (usually 1–3, not the whole suite). Testing
whole sections first keeps the number of sentences small.

### 7. Finish with a combined confirmation run

Cutting one sentence at a time misses two things:
- **Pairs.** In the arXiv study, 2 of 5 rule pairs did not simply add up, off by as much as 23
  points.
- **Duplicates.** Two sentences that say the same thing will each look removable alone.

After the per-sentence pass:
- Apply **all** candidate cuts together.
- Run the full suite, plus held-back cases, to avoid fitting the test set. skill-creator's
  description loop holds back 40% for the same reason. Holding back 40% of 5–10 cases leaves too
  few for the per-sentence pass. So:
  - aim for **15–20 mined cases per skill**, which is still under Anthropic's "20-50" start;
  - hold back about 5;
  - if a skill has fewer, take the held-back cases from a second mining pass over newer sessions.
- Use more runs here (for example 5–10 per case).
- If it drops, put the cuts back half at a time (delta debugging, as promptmin does) until it holds.

The PR shows this combined result, not only the per-sentence table.

### 8. Judge: keep it simple, test it, and keep it blind

- **Keep "unclear".** Anthropic recommends giving the judge an "Unknown". skill-creator's grader has
  no such answer and counts uncertainty as fail. That is stricter, but it hides judge doubt, so
  ours is better here. Count "unclear" separately, and if a variant raises the unclear count, treat
  it as a regression signal.
- **Judge each expectation alone, never side by side**, to decide cuts. skill-creator's blind
  comparator is told "ties should be rare". Position bias is worst when two answers are close in
  quality (Shi et al.), and closeness is exactly the trimming case. The comparator is fine for the
  final "is the trimmed version better overall" view, run in both orders.
- **Vote 3 times, 2 of 3 to pass**, as `claude plugin eval` does. This is cheap with a smaller judge
  model.
- **Hide which version produced the trace.** Strip the skill or CLAUDE.md text from what the judge
  sees, if the trace includes it (check in build step 1). Name runs by a random id, not "original" or
  "cut-12".
- **The judge must pass its own test before use.** The plan's labelled set is the right idea. Report
  agreement as kappa (agreement corrected for chance), not raw percent. A judge that always says
  "met" can score high raw agreement. With ~20–30 labelled traces the interval is wide, so treat the
  judge as advisory until it has more.
- **Prefer free checks.** Where a regex or a tool-call check can decide, use it. The plugin eval docs
  note a judge's answer "differs more the longer the text it has to read".

### 9. Mining: a phrase match only nominates

- Words like "no", "why", "instead", "don't" and an interrupt are a **first filter**, as Snowflake
  does with similarity. The decision is one LLM call per candidate, with a fixed answer shape:
  - is this a correction of the skill's work?
  - what was wrong?
  - what should it have done?
- Expectations are written as criteria from the owner's correction. Never copy the agent's own answer
  (Langfuse: the disliked output must not become the expected output).
- Keep the rejects with a reason, rather than dropping them, so a filter mistake can be seen.
- Every mined case starts as a **draft**. The owner approves the case set once per skill before it
  drives cuts. This is one batched review, not one question per case.
- Keep "rules that cite their origin story" as a case source. Nobody I found does this, and it fits
  CLAUDE.md well.

---

## What to reuse from skill-creator (Apache 2.0, so copying is allowed with the licence note)

| Piece | Reuse? | How |
|---|---|---|
| `scripts/run_eval.py` stream reading | **Copy the pattern** | Read `stream-json` line by line, spot a `tool_use` named `Skill`, strip `CLAUDECODE` so `claude -p` can run inside a session, worker pool with a cap. It tests the trigger only, so it is not our runner. |
| `run_eval.py` + `run_loop.py` (description tuning with 40% held back) | **Use as is** for the description line | Trimming the frontmatter description is a trigger question, and this already measures it. Our tool should hand the description to it, not test it sentence by sentence. |
| `agents/grader.md` | **Adapt** into `judge-guide.md` | Keep "evidence must show real substance, not surface compliance", the quote-the-evidence rule, and "critique the eval" (flag checks that would pass for a wrong output). Add "unclear". |
| `references/schemas.md` field names (`text`, `passed`, `evidence`) | **Adopt** | Then `eval-viewer/generate_review.py` can show our results for the owner's review with no new HTML. |
| `aggregate_benchmark.py` | **Don't rely on it for verdicts** | Mean ± stddev and a difference only, with no interval and no paired comparison. Our `compare_runs.py` needs per-case, per-expectation counts and the bounds above. |
| `agents/comparator.md` + `analyzer.md` | **Final summary only** | Not for per-sentence cuts (see 8). The analyzer's "always passes in both" and "high variance" checks are worth running on our results. |
| `SKILL.md` snapshot step (`cp -r … skill-snapshot/`) | **Adopt** | Same as our "original cached by hash". |

---

## Open risks

- **A clean temporary folder is not a real session.** Real sessions carry hooks, memory, other
  skills and long histories. McMillan reports compliance falling as a session goes on. That finding
  came from analysis after the fact, is not a steady decline, and I read only the abstract. So short
  test runs **may** overstate how well a rule holds. A sentence that looks unneeded early may matter late.
  Note this on every report.
- **Most sentences may be untestable from the logs.** If only a few skills have corrections, many
  sentences stay "untested". That is an honest result, but it may disappoint. Report the share
  covered.
- **Model changes undo verdicts.** Anthropic: "a skill that worked well last month might behave
  differently today". A "not needed" label is tied to one model and date. Store those with it, and
  rerun on model change.
- **Rewording is noisy.** Formatting alone moved scores by up to 76 points on a small open model
  (Sclar et al.). "Shorter works" verdicts need the same 10-run confirmation as cuts.
- **"Don't" rules matter most and are hardest to test.** In the arXiv study, every helpful rule was
  a "don't" rule. A "don't" only shows up when a case tempts Claude to do it. Mined corrections are
  the best source of such cases, which is a point for the plan's approach.
- **Unresolved disagreement on length.** Anthropic's docs say longer CLAUDE.md files "reduce
  adherence". McMillan found no measurable effect of file size, with Bayesian support for that. The
  arXiv study found the score flat from 0 to 50 rules. The "150–200 instructions" figure has no
  primary source I could find. Don't quote any of these as settled in the post.
- **Cost.** The plan's numbers assumed 3 runs per variant. The confirmation runs add about 10 runs
  per surviving cut, plus the final combined run. Still small next to the arXiv study's $2,000, but
  print it before running.
- **Things I could not confirm:** the CEUR leave-one-out / add-one-in paper (snippet only, not
  found); the "Reliability without Validity" judge paper (withdrawn by arXiv); traceval (page did not
  load); SkillReducer's method (abstract only).
