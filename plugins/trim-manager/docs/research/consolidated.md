# Checked findings: how to prove which sentences of a skill or CLAUDE.md earn their place

Checker's page, 2026-12-06. It is built from two independent passes,
`researcher-a-sources.md` / `researcher-a-design.md` and `researcher-b-sources.md` /
`researcher-b-design.md`, and from the plugin's build plan (not shipped here), including its section "Batching
the cuts". The checker re-opened the sources the plan leans on. This is the page to act on; the two
research pages stay as the record it came from.

## The short version

- **The plan's shape holds.** Run Claude headless (`claude -p`, Claude Code without the chat
  window) on tests mined from past sessions, cut text, keep a cut only if the tests still pass, and
  confirm all the cuts together at the end. Both researchers reached this independently, and the
  sources back it.
- **Four statements in the plan are wrong and need fixing:**
  - The arXiv paper did **not** use a same-length placeholder.
  - `claude plugin eval` **can** replay a later turn after a recorded conversation.
  - `--resume` does **not** work with `--no-session-persistence`.
  - "Borrow skill-creator's blind A/B comparison" is the wrong tool for deciding a cut.
- **The batching section needs two corrections.**
  - Textbook delta debugging (Zeller's *ddmin*) can cost far more than "a little more" than
    going one sentence at a time: up to n²+3n tests, which is 1,720 for 40 sentences.
  - The plan's own split-in-halves flow is a simpler cousin of ddmin. Its worst case is about
    double the one-at-a-time count, not "a little more".
- **Noise is the main enemy.**
  - A version that passes 3 runs out of 3 could still fail up to 63% of the time (95% bound). The
    maths checks out.
  - Even 10 out of 10 leaves room for a 26% failure rate.
  - So "not needed" has to be earned at the final confirmation, and every label says how big a
    drop it ruled out.

```mermaid
flowchart LR
  P[plan claim] --> Q{re-opened source}
  Q -->|both researchers agree, source agrees| OK[keep]
  Q -->|source contradicts plan| FIX[fix the plan]
  Q -->|only one researcher, or snippet only| FLAG[keep, flagged]
```

**Terms used once:**
- **Ablation**: remove a piece and measure the change.
- **ddmin / delta debugging**: Zeller's method for shrinking an input while a test keeps giving the
  same answer. It tries big chunks first and goes finer only where a removal changes the answer.
- **1-minimal**: no single further piece can be removed without changing the answer. It is not
  the smallest possible input overall.
- **95% upper bound**: the worst failure rate the data cannot yet rule out.

## How each source was read

- **Raw**: the checker read the source's own text (a local file, the page's text, or the PDF
  pages).
- **Summarised**: a fetch tool's small model read the page and answered questions. Quotes passed
  through it.
- **Snippet**: seen only in a search result.

## Claim by claim

### 1. arXiv 2604.11088, "Guardrails Beat Guidance" (per-rule CLAUDE.md ablation)

The checker saved the HTML and searched its raw text.

| claim | A | B | source says (raw) | verdict |
|---|---|---|---|---|
| Held fixed: agent, model, prompt, tools; one model (Opus 4.6), one benchmark (SWE-bench Verified) | yes | yes | "holding the agent, model, prompt template, and tooling fixed" | **Agree, confirmed** |
| 18 rules: 3 shaping, 4 distorting, 11 inert | yes | yes | same | **Agree, confirmed** |
| Runs per rule in the per-rule test (Exp. 4a) | "not stated; looks like 1" | not addressed | Not stated. Exp. 4 is "1,688 runs on 35 tasks". That total breaks down exactly at one run per task per variant: 19×35 + 18×17 + 17 + 5×4×35 = 1,688. | **A only; consistent with one run, still not stated by the paper** |
| A same-length placeholder separates "any text" from "what the rule says" | no | no | No filler or length control, no token counts. "A sharper test would compare full rule files against minimal primes … we leave this to future work." The "any text helps" finding comes from random and shuffled rule files. | **Agree: the plan's row is wrong.** The placeholder is our idea. |
| "Don't X" rules helped, "do X" rules hurt | yes, fragile | yes, fragile | Holds at the 3- and 5-point thresholds (p = 0.029), weakens at 7 (p = 0.067), gone at 10 (p = 0.25). The one significant rule "would not survive a strict multiple-comparison correction". | **Agree.** The plan's "often helped" overstates it: it was 4 rules of 18. |
| Re-run reliability 88.2% on 17 "solved" tasks | yes | yes | yes | **Agree, confirmed** |
| "The same no-rules setup moved 10 points" (50.0% vs 60.3%) | yes | yes | True, but Exp. 1 was a "single trajectory per task" and Exp. 2 "averaged over three seeds". The authors put part of the gap down to single-run noise. | **Agree on the numbers; soften the wording.** It shows single runs are noisy, not that one setup drifted. |
| 2 of 5 rule pairs did not add up (worst off by 22.9 points) | yes | yes | (summarised) | **Agree** |
| Cost about $2,000 for over 5,000 runs | yes ($0.40 a run, worked out) | yes | Both figures are in the text. The paper also says "∼$5 per task-condition". | **Agree.** A's $0.40 is worked out, not stated. |

### 2. Anthropic's skill-creator (local copy, raw; licence Apache 2.0, confirmed in `LICENSE.txt`)

| claim | A | B | source (raw) | verdict |
|---|---|---|---|---|
| `scripts/run_eval.py` tests only whether the description triggers the skill, through `claude -p --output-format stream-json`, and strips `CLAUDECODE` so it can run inside a session | yes | yes | lines 72–83 | **Agree, confirmed** |
| 3 runs per query, trigger threshold 0.5, 10 workers | yes | yes | CLI default `--runs-per-query 3` (the function's own default is 1), `--trigger-threshold 0.5`, `--num-workers 10` | **Agree, confirmed** |
| The tuning loop holds back 40% and picks the winner on held-back cases | yes | yes | `run_loop.py` `--holdout 0.4`; SKILL.md line 394 | **Agree, confirmed** |
| The comparator is blind but told "ties should be rare" | yes | yes | `comparator.md` line 85 | **Agree.** Don't use it to decide a cut, because "not needed" is a tie. |
| The grader has no "unclear" verdict; "burden of proof to pass is on the expectation"; no partial credit | implied | yes | `grader.md` lines 99, 223 | **Agree** |
| How skill-creator runs a skill body | not stated | not stated | It runs bodies with **in-session subagents** (SKILL.md line 171, "spawn two subagents"), not `claude -p`. `claude -p` is used only for the trigger test and for rewriting the description (`improve_description.py`). | **Checker's finding.** Its stream reader is reusable, but it has no body-runner to copy. |
| The blog (Mar 3, 2026): blind comparators, benchmark mode, 5 of 6 skills triggered better, no word on variance | yes | yes | summarised fetch | **Agree** |

### 3. `claude plugin eval` (docs page, raw text searched)

| claim | A | B | source | verdict |
|---|---|---|---|---|
| `context.history_file`: "A `.jsonl` transcript in the case directory to resume. The case's prompt becomes the next user turn" | yes | yes | yes. Such a case runs only one version by default when the target is a folder. | **Agree: the plan's third reason is wrong** |
| No CLAUDE.md loads, from above the workspace or inside it | yes | yes | "no `.claude/` directory, `CLAUDE.md`, or `.mcp.json` loads" | **Agree: the plan's main reason holds** |
| It only compares with the plugin against without it | yes | weaker | You can run one version (`--ablation none`) twice, once per folder, and compare the results. The docs describe `--ablation none`; nobody has tried the two-folder comparison. | **B only. It weakens the plan's reason, but nobody has tried it.** |
| 3 runs per case; an LLM judge passes on 2 of 3 votes | yes | yes | yes | **Agree, confirmed** |
| `--max-cost-usd` | — | "not a CLI flag" | It **is** a `claude plugin eval` flag. For `claude -p` the flag is `--max-budget-usd` (from `--help`). | **B is half right.** The plan's `--max-cost-usd` can only be our own script's total cap, with `--max-budget-usd` passed on each call. |

### 4. Claude Code CLI facts (`claude --help`, v2.1.337, raw)

| claim | A | B | source | verdict |
|---|---|---|---|---|
| `--no-session-persistence` sessions "can't be resumed" | — | yes | the help text says exactly that | **B only, confirmed. The plan's `run_eval.py` command is wrong.** |
| `--max-budget-usd` exists, print mode only | — | yes | yes | **B only, confirmed** |
| `--bare` skips CLAUDE.md discovery and needs an API key | — | yes | flag present; the API-key detail was not re-checked | **B only, partly confirmed** |

### 5. `/doctor prompt-audit` (memory docs page, raw)

- Only B found it.
- **Confirmed:** it finds instructions written for older models, references to missing files or
  commands, and files that contradict each other. It proposes edits and changes nothing until
  asked. It covers CLAUDE.md, AGENTS.md, and the rules, skills, commands and subagents under
  `.claude/`. It needs v2.1.283 or later; this machine has 2.1.337.
- It is a command typed inside a session, so `claude --help` doesn't list it. The checker did not
  run it.
- The same page says to keep each CLAUDE.md "under 200 lines" because "Longer files … reduce
  adherence". This is **200 lines**, not the plan's "150–200 instructions". Neither researcher
  found a primary source for the instruction count (B traced it to blogs citing IFScale, a
  snippet).

### 6. Run counts: the "3 of 3 can hide 63%" figure

- B computed it; A made the same point another way (with 72 results, a 5-point drop happens by
  chance about 1 time in 5). The plan's "both researchers noted" is fair in spirit, but the 63% is
  B's alone.
- **The maths was re-done.** For zero failures in n runs, the one-sided 95% upper bound on the
  failure rate is 1 − 0.05^(1/n):

  | n | bound |
  |---|---|
  | 3 | 63.2% |
  | 10 | 25.9% |
  | 30 | 9.5% |

  A two-sided 95% interval gives 70.8% at n = 3.
- **B's other figures check out:**
  - Two identical versions passing 70% of the time, 3 runs each, show different counts 65% of the
    time.
  - 10 of 10 at a true 75% pass rate happens 5.6% of the time.
- **A's figures check out:** ±11.7 points of noise at 72 results; about 5.4 points at 240 results
  (one-sided).
- **Caveat (both researchers):**
  - These treat runs as independent. Runs of the same case are not, so the real noise is larger.
  - The bound is per check, not per suite.
- **Disagreement:** A says the KTH paper's "9 runs for a 2-point effect" is "the same order of
  magnitude"; B says it does not transfer, because it came from a 500-task benchmark. **B's
  reasoning is sounder**, since the power depends on the number of tasks.

### 7. Delta debugging (Zeller and Hildebrandt, IEEE TSE 2002; pages 5–6 read raw)

- **It is the standard method.**
  - ddmin minimises an input while a test keeps giving the same answer.
  - It tests both each chunk and each chunk's complement (everything except that chunk).
  - When neither changes the answer, it doubles the number of chunks.
- **It promises 1-minimal, not smallest:** "ddmin(c) is 1-minimal" (Proposition 11).
- **Cost:**
  - Worst case: |c|² + 3|c| tests (Proposition 12), so **1,720 tests for 40 sentences**.
  - Best case, when one element alone causes the outcome: at most 2·log₂|c| (Proposition 13).
  - The paper: "it is unlikely that an n-character input requires n²+3n tests".
- **Direction.** Classic ddmin keeps a removal when the input **still fails**. Ours keeps a removal
  when the suite **still passes**. That flip is fine as long as the full document passes and the
  empty one fails. The plan's step 1 (drop cases that pass with the whole document removed) is
  exactly that precondition.
- **It assumes a repeatable test.** The paper uses pass, fail and "unresolved" outcomes. It has no
  notion of a flaky pass, so cuts kept after only 3 runs pile up noisy decisions. This makes the
  plan's final 10-run joint check essential.
- **The plan's flow is not textbook ddmin.** It cuts a whole section, and if that fails it halves
  it, following the document's own structure.
  - That is closer to **hierarchical delta debugging** (Misherghi and Su, ICSE 2006), which runs
    delta debugging level by level down a tree. It was seen as a snippet only.
  - Its worst case: if every sentence is needed, splitting a section of s sentences down to single
    sentences tests 2s − 1 pieces, **about double** the one-at-a-time count.
  - The flow also doesn't say what happens to the other half after one half passes. ddmin would go
    on to test it.
- **Not re-opened:**
  - "the method behind C-Reduce". C-Reduce is usually described as going beyond delta debugging,
    so say "the same family as C-Reduce".
  - The plan's "8–15 suites / 25–40 suites" table cells. They are estimates nobody has checked.
- **Applied to prompts (B only):**
  - promptmin (README, summarised) uses ddmin by default. It has sections, blocks or sentences as
    units, repeat checks (`--stability-n`, k of n), `--confirm-final`, a keep marker and a run
    budget. **No licence is stated**, so take its ideas, not its code.
  - SkillReducer (arXiv 2603.29919, abstract only) mentions "adversarial delta debugging" for
    skill **descriptions** only, and the wording is ambiguous.

### 8. Where the two researchers disagree on design

| question | A | B | checker |
|---|---|---|---|
| How a mined correction becomes a test | Keep the plan's replay as a real second turn; risk: the reply may not fit a different first answer | Default to a "does not do X" check on the **first** reply; replay only when the behaviour lives in turn two | No source settles it. **Take B's default.** A trimmed skill should prevent the mistake, not recover from it, it halves the cost, and it avoids A's own risk. |
| "Unclear" judge verdicts | Count as not met; report the rate | Count separately; a rise is a regression signal | Compatible. Count as not met **and** report the rate per variant. |
| Suite size | 8 cases; never cut on fewer than 3 cases that guard a sentence | 15–20 cases, about 5 held back (Anthropic: "20-50 simple tasks … is a great start") | B has the source. The plan's 5–10 cannot spare held-back cases. |
| If the joint run fails | Put cuts back one by one, largest first | Put back by halves (as delta debugging does) | The plan took B's. ddmin supports it on cost. |
| Caching the original | Not across days; run it in the same batch as its variants | Run it more (10 runs), reuse | Both. Cache per batch and per date, at 10 runs. |
| Is mining corrections new work? | Nothing found that does it | Community skills flag "No", "Don't" and count corrections (snippets, not opened) | **Not settled.** B's counter-examples are snippets. Say "we found no published tool that replays mined corrections as tests". Don't claim nobody mines corrections. |
| ETH "Evaluating AGENTS.md" numbers | Developer-written +2.4%, LLM-written −0.5/−2% | about +4% and −3%; version flag: ICLR says "no improvement" | Not re-opened. Don't quote numbers in public without citing the version. |

### 9. Claims resting on a snippet or a single summarised read (flagged, not used)

- IFScale "68% at 500 instructions".
- The CEUR sentence-level leave-one-out paper (existence unconfirmed).
- konomi-ablate's "one-point drop is noise on ~20 items".
- Kumar AACL 2026.
- "Identical Runs, Different Results" (fetch failed).
- The withdrawn "Reliability without Validity" judge paper.
- The Boris Cherny "add back line by line" quote (second-hand).
- C-Reduce's relation to ddmin.
- Hierarchical delta debugging's details.
- The three dev.to CLAUDE.md posts and the MLflow, eval-magic and Medium links in the plan's table
  (neither researcher opened them).

## What changes in the plan

1. **"Who else does this", arXiv row.**
   - Remove the claim that the paper used a placeholder.
   - Say "any rule file beat none, and random rules tied hand-picked ones; the same-length
     placeholder is our own control".
   - Change "often helped" to "4 of 18 rules; the pattern fades at a 10-point threshold".
2. **skill-creator row.**
   - Change "borrow its blind A/B comparison" to: borrow its grader rules, its stream reader and
     its trigger-tuning loop.
   - Use the comparator only for a final overall view, run in both orders.
   - Note that its body evals use subagents, not `claude -p`.
3. **Why not `claude plugin eval`.**
   - Drop "a correction cannot be a real second message"; `history_file` does that.
   - Soften "never two versions" to "possible by running it twice, but not built in".
   - The CLAUDE.md reason stands, and it is enough.
4. **`run_eval.py`.**
   - Don't pair `--resume` with `--no-session-persistence`. Keep the session and delete it after.
   - Pass `--max-budget-usd` on each call. `--max-cost-usd` stays our script's total cap.
5. **Corrections default to a first-turn "does not do X" check.** Replay a second turn only when
   the behaviour lives there.
6. **`compare_runs.py` rule (plan line 123).** Replace "within a set margin over ≥3 runs" with
   this:
   - screen at 3 runs;
   - confirm at 10 runs, with "never do X" checks at 10 of 10;
   - set the margin from an original-against-itself run;
   - give every "not needed" the size of drop it rules out.
7. **Suite size.** 15–20 cases per skill, about 5 held back, instead of 5–10.
8. **Batching section.**
   - Call the method "structural delta debugging, the same family as Zeller's ddmin and C-Reduce".
   - State its worst case as about double one-at-a-time (textbook ddmin: n²+3n).
   - Say what happens to the untested half after a half-cut passes.
   - Mark the savings table as an estimate.
   - Keep the 10-run joint confirmation as non-negotiable, because ddmin assumes a repeatable test.
9. **Free first pass.** Run `/doctor prompt-audit` before our own duplicate check.
10. **"150–200 instructions".** Replace with the docs' "under 200 lines per CLAUDE.md". Label it
    guidance, not a measured limit.
11. **Labels.** Add "can't tell" (inside the noise, kept) beside "untested".

## References (for the post)

| title | URL | read | what it shows |
|---|---|---|---|
| Zhang et al., "Guardrails Beat Guidance" (arXiv 2604.11088) | https://arxiv.org/html/2604.11088 | raw (searched) + summarised | Removing CLAUDE.md rules one at a time: 3 of 18 helped, 4 hurt, 11 did nothing; fragile, likely one run per variant |
| Zeller & Hildebrandt, "Simplifying and Isolating Failure-Inducing Input" (IEEE TSE 2002) | https://www.st.cs.uni-saarland.de/papers/tse2002/tse2002.pdf | raw (pp. 5–6) | The ddmin algorithm; 1-minimal result; worst case n²+3n tests, best case 2·log₂n |
| Misherghi & Su, "HDD: Hierarchical Delta Debugging" (ICSE 2006) | https://www.cs.ucdavis.edu/~su/publications/icse06-hdd.pdf | snippet | Delta debugging applied level by level down a structured input |
| Anthropic, "Improving skill-creator" (2026-03-03) | https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills | summarised | Skill evals, benchmark mode, blind comparators; no statistics |
| skill-creator plugin (Apache 2.0) | local plugin cache, `skill-creator/` | raw | Trigger test via `claude -p`; grader and comparator rules; 40% held-back tuning loop |
| Claude Code docs, "Test plugins with evals" | https://code.claude.com/docs/en/plugin-evals | raw (searched) | 3 runs per case, 2-of-3 judge votes, `history_file` resumes a transcript, CLAUDE.md never loads |
| Claude Code docs, "How Claude remembers your project" | https://code.claude.com/docs/en/memory | raw (searched) | "Under 200 lines" guidance; `/doctor prompt-audit` |
| agentskills.io, "Evaluating skill output quality" | https://agentskills.io/skill-creation/evaluating-skills | summarised (researchers: raw/summarised) | Drop checks that pass with and without the skill; "try removing instructions" |
| Bjarnason et al., "On Randomness in Agentic Evals" (arXiv 2602.07150) | https://arxiv.org/html/2602.07150v2 | summarised (researchers) | Single-run scores swing 2–6 points even at temperature 0 |
| Shi et al., "Judging the Judges: position bias" (arXiv 2406.07791) | https://arxiv.org/html/2406.07791v9 | summarised (researchers) | Judges are most order-biased when two answers are close, which is every trim |
| Gloaguen et al., "Evaluating AGENTS.md" (arXiv 2602.11988) | https://arxiv.org/html/2602.11988 | summarised (researchers; version-dependent wording) | Context files help little and cost about 20% more; agents still follow them |
| Anthropic, "Demystifying evals for AI agents" | https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents | summarised (researcher B) | Multiple trials; "20-50 simple tasks drawn from real failures"; let the judge say "Unknown" |
| promptmin README | https://cdn.jsdelivr.net/npm/promptmin@1.0.2/README.md | summarised | ddmin applied to prompts, with repeat checks and a final re-check; no licence stated |
| SkillReducer (arXiv 2603.29919) | https://arxiv.org/abs/2603.29919 | summarised (abstract only) | Shrinking 600 skills kept quality; delta debugging for descriptions |
| ProCut (arXiv 2508.02053) | https://arxiv.org/html/2508.02053v2 | summarised (researcher B) | Segment-level prompt pruning in production; leave-one-out vs Shapley cost |
| konomi-ablate | https://github.com/sjgant80-hub/konomi-ablate | summarised (researcher A) | Leave-one-out with "inconclusive, never dead", protected clauses, joint run |
| instruction-evals | https://github.com/vtikyani/instruction-evals | summarised (researcher A) | Past lessons as test cases, each naming the rule it protects |
| skill-retro | https://alirezarezvani.github.io/claude-skills/skills/engineering/skill-retro/ | summarised (both) | Finds skill use in Claude Code session logs; grades sessions; no correction detector |
| Snowflake, agent feedback to evals | https://docs.snowflake.com/developer-guide/cortex-ai-cookbook/agent-feedback-to-evals | summarised (researcher B) | Corrections become draft tests, reviewed by a person; filter, then confirm |
