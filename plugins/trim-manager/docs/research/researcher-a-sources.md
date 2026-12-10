# Researcher A: sources

Question: how do people test whether each sentence of an agent's instructions changes what the
agent does, trim the ones that don't, and build those tests from real past sessions?

Researched 2026-12-06. Independent of researcher B (whose files were not opened).

**How to read the "status" column.**
- **FETCHED (text)**: I read the page's own words (local file, or a page the fetch tool returned in
  full). Quotes are exact.
- **FETCHED (summarised)**: the fetch tool returned a summary of the page made by a small model, not
  the raw text. Quotes in those rows came through that summariser; they are very likely right but
  should be re-opened before being quoted in public.
- **SNIPPET**: seen only in a search result. Not read.
- **FETCH FAILED**: tried, got nothing readable.

## 1. The core sources the brief named

### 1.1 arXiv 2604.11088, "Guardrails Beat Guidance" (per-rule CLAUDE.md ablation)

- URL: https://arxiv.org/html/2604.11088 (v2)
- Status: FETCHED (summarised), three separate fetches with different questions.
- Authors: Xing Zhang, Guanghui Wang, Yanwei Cui, Wei Qiu, Ziyuan Li, Bing Zhu, Peiyang He (AWS
  Generative AI Innovation Center; HSBC). One agent (Claude Code), one model (Claude Opus 4.6 on
  Bedrock), one benchmark (SWE-bench Verified, Python bug fixes).

Method:
- 679 rule files scraped (486 CLAUDE.md, 193 .cursorrules) → 25,532 rules after filtering.
- Ran all 500 SWE-bench Verified tasks 3 times with no rules, kept the 58 "discriminative" tasks
  solved 1 or 2 times out of 3 (tasks that always pass or always fail can't show a difference).
  Experiment 4 used a 35-task subset.
- Swapped the CLAUDE.md file before each run, holding agent, model, prompt and tools fixed.
- About 5,000 runs in all, "roughly $2,000" (so about $0.40 a run).
- **Experiment 4a (per-rule ablation):** 18 hand-picked rules, all present = 65.7% (23 of 35 tasks).
  Each rule removed alone. A rule counts as "shaping" if removing it drops the score by more than
  5 points, "distorting" if removing it raises the score by more than 5 points, "inert" otherwise.
  **Runs per rule are not stated** in the paper; the pass rates are multiples of 1/35, which
  suggests one run per task per variant, but the paper does not confirm it.
- Experiment 4b: each rule alone on 17 tasks the baseline solves; 4c: five rule pairs removed
  together to test whether effects add up.

Findings (as reported):
- Polarity: the 3 "shaping" rules were all prohibitions ("No unrelated refactor" +20.0, "No new
  dependencies" +8.6, "No unrelated files" +5.7). The 4 "distorting" rules were all "do X" rules
  ("Follow code style" −14.3, "Read test files" −14.3, "Handle edge cases" −11.4, "Preserve compat."
  −8.6). The other 11 were inert. Fisher exact test on the 3-vs-4 split: p = 0.029.
  Quote: "every individually beneficial rule is a negative constraint".
- **The polarity result is fragile, by the authors' own check:** "The 5pp shaping/distorting
  threshold is a choice." Same split at 3 and 5 points; p = 0.067 at 7 points; gone at 10 points
  (p = 0.25). It would not survive correction for testing 18 rules at once.
- Run-to-run noise: on 17 tasks the baseline "solves reliably (88.2% on re-run)", so "each task has
  an ≈11.8% chance of flipping under run-to-run variance alone."
- The no-rule baseline scored 50.0% in Experiment 1 and 60.3% in Experiment 2: the same setup moved
  10 points between experiments.
- Pairs: 3 of 5 rule pairs roughly added up (error under 10 points); 2 did not, worst 22.9 points.
- Any rules at all helped: "Every rule condition outperforms the 50.0% no-rule baseline by
  6.9–13.8pp", and "random rules tie with curated rules at 63.8%". The authors call this priming
  ("the mere presence of structured, on-topic instruction nudges the agent into a more careful
  problem-solving mode") and say it is a hypothesis.
- Rule count 0 to 50 made little difference: "Pass rates remain stable across rule counts from 0 to
  50."

**Prompt-length control: there is none.** Experiment 1's conditions are curated, random, popular,
matched-domain, mismatched-domain, native-only and shuffled (real sentences reordered). No filler,
placeholder or length-matched condition, and token counts are not reported. The paper names this as
future work: "A sharper test would compare full rule files against minimal primes." **The plan's
table (row 1) says the paper "separates the effect of having any text there from the effect of what
the rule says" and suggests a same-length placeholder; the first half is only loosely true (random
and shuffled rules), and the placeholder is our idea, not theirs.**

Authors' own framing: "We frame these as scoped empirical findings rather than universal laws."

### 1.2 Anthropic blog: "Improving skill-creator: test, measure and refine agent skills"

- URL: https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills
- Status: FETCHED (summarised). Dated 2026-03-03.
- Claims: evals (test prompts plus a description of good output); a benchmark mode tracking pass
  rate, elapsed time and tokens; "Skill-creator now spins up independent agents to run evals in
  parallel", each "in a clean context with its own token and timing metrics"; comparator agents
  "judge outputs without knowing which is which, so you can tell whether a change actually helped";
  description tuning against should-fire and shouldn't-fire prompts improved triggering on 5 of 6
  public document skills.
- Two uses named: catching regressions on a new model, and "If the base model starts passing your
  evals without the skill loaded, that's a signal" the skill is no longer needed.
- The blog gives **no** variance handling, run counts or statistics.

### 1.3 skill-creator, local copy (the code itself)

- Path: `~/.claude/plugins/cache/claude-plugins-official/skill-creator/unknown/skills/skill-creator/`
- Status: FETCHED (text): read `SKILL.md`, `agents/comparator.md`, `agents/grader.md`,
  `agents/analyzer.md` (first 80 lines), `scripts/run_eval.py`, `scripts/run_loop.py`, parts of
  `scripts/aggregate_benchmark.py` and `scripts/improve_description.py`. Licence: Apache 2.0
  (`LICENSE.txt`), so copying with the notice kept is allowed.

What each piece really does:
- **`scripts/run_eval.py` (trigger test).** Writes a temporary command file
  `.claude/commands/<skill>-skill-<uuid>.md` holding only the description, runs
  `claude -p <query> --output-format stream-json --verbose --include-partial-messages`, and watches
  the stream: the first `tool_use` that is `Skill` or `Read` and names the temporary file counts as
  "triggered"; any other first tool counts as not triggered. It strips the `CLAUDECODE` environment
  variable so `claude -p` can run inside a Claude Code session ("The guard is for interactive
  terminal conflicts; programmatic subprocess usage is safe."). Runs each query `--runs-per-query`
  times (default 3), 10 workers, and passes a should-trigger query if its trigger rate ≥ 0.5.
  **It only tests the description, never the skill body.**
- **`scripts/run_loop.py` (trigger tuning loop).** Splits the queries 60/40 into train and held-out
  test, stratified by should/shouldn't trigger (`--holdout 0.4`, seed 42). Each round: evaluate,
  then ask `claude -p` for a better description using train results only ("Strip test scores from
  history so improvement model can't see them"), up to 5 rounds. Picks the winner "by TEST score
  rather than train score to avoid overfitting" (SKILL.md line 394).
- **`SKILL.md` trigger advice:** 20 queries, 8–10 should-fire and 8–10 shouldn't; "the most
  valuable ones are the near-misses"; "Claude only consults skills for tasks it can't easily handle
  on its own", so trivial prompts are poor tests.
- **`agents/grader.md`:** per-expectation PASS/FAIL with quoted evidence. "When uncertain: The
  burden of proof to pass is on the expectation." "No partial credit." It also critiques the tests:
  "A passing grade on a weak assertion is worse than useless — it creates false confidence."
- **`agents/comparator.md` (blind A/B):** gets two outputs labelled A and B, builds its own rubric
  (correctness, completeness, accuracy, organisation, formatting, usability, 1–5 each), scores both,
  picks a winner. Expectations are only "secondary evidence". **"Be decisive - ties should be rare.
  One output is usually better, even if marginally."** No order swap.
- **`agents/analyzer.md`:** after the blind verdict, "unblinds" and reads both skills and
  transcripts to say why the winner won.
- **`scripts/aggregate_benchmark.py`:** mean, standard deviation (sample, n−1), min, max per
  configuration, and the difference between the two.
- Baseline when improving a skill: "the old version. Before editing, snapshot the skill"
  (SKILL.md line 186).

### 1.4 agentskills.io: "Evaluating skill output quality"

- URL: https://agentskills.io/skill-creation/evaluating-skills
- Status: FETCHED (text).
- Case = prompt + expected output + optional files, in `evals/evals.json`. "Start with 2-3 test
  cases." Run each "twice: once with the skill and once without it (or with a previous version)."
- Assertions written after the first run: "you often don't know what 'good' looks like until the
  skill has run." Good ones are specific and checkable; weak ones are vague or too brittle.
- Grading: "Require concrete evidence for a PASS. Don't give the benefit of the doubt." Use scripts
  for mechanical checks: "scripts are more reliable than LLM judgment for mechanical checks".
- Blind comparison is a TIP, not the core: it "complements assertion grading".
- "Standard deviation (`stddev`) is only meaningful with multiple runs per eval."
- **"Remove or replace assertions that always pass in both configurations."** "Study assertions that
  pass with the skill but fail without. This is where the skill is clearly adding value."
- "Keep the skill lean. ... If pass rates plateau despite adding more rules, the skill may be
  over-constrained — try removing instructions and see if results hold or improve."
- "Explain the why. Reasoning-based instructions ... work better than rigid directives".

### 1.5 skill-retro (alirezarezvani)

- URL: https://alirezarezvani.github.io/claude-skills/skills/engineering/skill-retro/ and
  https://github.com/alirezarezvani/claude-skills/tree/main/engineering/skill-retro
- Status: FETCHED (summarised), both pages. Script and rubric contents not shown.
- Reads Claude Code `~/.claude/projects` JSONL and Codex rollouts (`--days 90`, `--repo`,
  `--sessions-dir`). Finds skill use from `Skill` tool calls, `<command-name>` markers in user turns
  (read before an injected-content filter strips them; namespaced `/plugin:foo` maps to `foo`), and
  SKILL.md path mentions. Samples newest first.
- "Transcripts are condensed, secret-redacted, chmod-0600, and never uploaded."
- An agent grades each session with rubric **labels**, not numbers ("Never invent numeric scores —
  the aggregator derives them from labels"); the aggregator rejects unknown labels and reasons under
  20 characters; `insufficient_evidence` when there is nothing to judge.
- Draft edits must cite sessions: "Every suggestion traces to a scored session". "Zero suggestions
  is a valid success". Files change only after a yes per skill.
- **No correction detector is described.** It grades sessions; it does not turn corrections into
  replayable tests and does not ablate.

## 2. Other tools that do the same job

### 2.1 Claude Code `claude plugin eval` docs

- URL: https://code.claude.com/docs/en/plugin-evals
- Status: FETCHED (text).
- "One run of a non-deterministic agent tells you little, so each case runs three times by
  default." Case score = mean over runs; passes at `--threshold`, default 1.0.
- With-plugin vs no-plugin arms; Δ is the difference.
- **Judge:** an `llm` grader passes when "A judge model votes PASS on the rubric in at least two of
  three votes." Its advice: keep `llm` graders for short outputs with "concrete PASS and FAIL
  conditions"; give each case one grader on the result and one on the steps; "If a case's
  `tool_used: Skill` grader passes but `Δ` is negative, suspect the judge before the plugin. A small
  judge model can mark a correct answer wrong because it's formatted differently".
- A `baseline` grader checks a run "at least as well as the reference transcript".
- **`context.history_file`: "A `.jsonl` transcript in the case directory to resume. The case's prompt
  becomes the next user turn."** So a correction can be replayed as a real later turn after a
  recorded conversation.
- Isolation: "no `.claude/` directory, `CLAUDE.md`, or `.mcp.json` loads from above the workspace or
  inside it" and personal CLAUDE.md is absent. Confirms it cannot test CLAUDE.md.
- `--max-cost-usd` stops new runs once the estimate is spent.

### 2.2 konomi-ablate (sjgant80-hub)

- URL: https://github.com/sjgant80-hub/konomi-ablate
- Status: FETCHED (summarised). Small project; claims unverified by use.
- "Leave-one-out ablation for system prompts: delete a clause, test whether the eval actually moved,
  and cost the dead tokens."
- Splits by `line`, `bullet`, `sentence` or `block`. You run your own eval and feed scores back.
- Labels: `DEAD`, `LOAD_BEARING`, `HARMFUL`, `PROTECTED`, `INCONCLUSIVE`, decided by an exact sign
  test: "Movement that doesn't beat a coin is `INCONCLUSIVE`, never `DEAD`."
- Protected axes: a clause that moves `safety` or `grounding` is never `DEAD` even if the total is
  flat.
- **Joint run:** removable clauses are only candidates; "Until the joint run, this batch is not
  certified."
- **Render the original through the same splitter as the variants**, so whitespace changes from
  reassembly are not mistaken for an effect (`renderDrift()`).
- Limit it states: clauses guarding cases absent from your test set can look dead and still matter.
- Search snippet (not confirmed on the page): on about 20 items, a one-point drop is noise.

### 2.3 instruction-evals (vtikyani)

- URL: https://github.com/vtikyani/instruction-evals
- Status: FETCHED (summarised).
- "Regression tests for AI agent instructions (CLAUDE.md, rules, skills): replay past lessons
  against any commit, graded by a second model". A case is "a past lesson written as a question
  plus a pass criterion", with a **`protects`** field naming the instruction section it guards.
- Advice: "Ask the question the way it came up when the agent got it wrong, not as a quiz about the
  rule." Judge "strict on facts and lenient on phrasing".
- Runs `claude -p` in a `git worktree` at a chosen commit, with the case file deleted from the
  worktree so the answering model can't read the criteria; Read/Grep/Glob only. Default judge
  `haiku`. One run per case; fails the whole run on any fail.

### 2.4 evals-from-sessions (ibragim-bad)

- URL: https://www.claudepluginhub.com/plugins/ibragim-bad-evals-from-sessions
- Status: FETCHED (summarised).
- Turns session JSONLs into Harbor eval tasks with two human checkpoints (approve the candidate
  list, approve each spec). Copies sessions and runs gitleaks first. Two modes: private (repo
  snapshot) or shareable (re-authored synthetic task). Checks its checker: a do-nothing solution
  must fail, the reference must pass 5 of 5, near misses must fail. Runs a leak probe. Classifies
  each failure as model mistake, ambiguity, or checker false negative.

### 2.5 Leave-one-out for agents (DEV, Ayush Verma)

- URL: https://dev.to/ayush_verma_053149e2bdad7/finding-the-ai-agents-that-actually-matter-building-agent-ablation-14hm
- Status: FETCHED (summarised).
- "If removing an agent changes the verdict, that agent is load-bearing." Blind spot: "It does not
  currently detect situations where multiple agents only become important together." Assumes a
  deterministic decision; noisy ones would need repeated sampling.

## 3. Noise and how many runs

### 3.1 "On Randomness in Agentic Evals" (arXiv 2602.07150)

- URL: https://arxiv.org/html/2602.07150v2
- Status: FETCHED (summarised).
- 60,000 runs on SWE-bench Verified, 3 models, 2 agent setups, 10 runs per setup, temperature
  including 0.
- "single-run pass@1 estimates vary by 2.2 to 6.0 percentage points depending on which run is
  selected". Variance persists at temperature 0. Runs split early (median first divergence within
  the first 1% of tokens).
- Power analysis: at median spread, detecting a 2-point gain needs about 9 runs; a 1-point gain about
  36. (Search snippets attributed these figures to 2609.33812; the fetched page puts them here.)
- Recommends several runs per task, sizing run count by power analysis, and reporting both the
  optimistic and pessimistic bounds.

### 3.2 Others seen only as snippets

- "Identical Runs, Different Results" (arXiv 2609.33812): FETCH FAILED (PDF unreadable).
- τ-bench (arXiv 2406.12045), definition of pass^k (all k tries succeed): SNIPPET.
- "Beyond pass@1" (arXiv 2603.29231): SNIPPET.
- Hierarchical statistical framework for agent reliability (arXiv 2611.19614): SNIPPET.

## 4. How reliable an LLM judge is

### 4.1 "Judging the Judges: position bias" (Shi et al., arXiv 2406.07791)

- URL: https://arxiv.org/html/2406.07791v9
- Status: FETCHED (summarised; last 5% of the page not read).
- Position bias (preferring whichever answer is shown first or second) is systematic, not noise:
  position consistency ranged from about 0.57 (Claude-3-Haiku) to 0.82 (Claude-3.5-Sonnet, GPT-4)
  on MTBench, and 0.23 for Claude-3-Haiku on DevBench. Capable judges repeat their own verdicts >0.95
  of the time.
- "as the answer quality gap enlarges, judges generally become more position consistent". So bias is
  **worst exactly when the two answers are close**, which is the trimming case.
- Method: judge each pair in both orders; a flip counts as a tie.

### 4.2 Seen as snippets only

- MT-Bench / Chatbot Arena (Zheng et al., arXiv 2306.05685): high agreement with humans, but order
  and self-preference biases. SNIPPET.
- Kumar (AACL 2026, https://aclanthology.org/2026.aacl-long.207.pdf): judge reliability is
  item-specific, must hold under repeat, swap and format change. SNIPPET.
- arXiv 2408.13006 (judge = model + prompt template). SNIPPET.
- Wikipedia "LLM-as-a-Judge" (secondary; calibration claims). SNIPPET.

## 5. Do instruction files help at all, and what to cut

### 5.1 "Evaluating AGENTS.md" (Gloaguen et al., ETH, arXiv 2602.11988, ICLR 2026)

- URL: https://arxiv.org/html/2602.11988
- Status: FETCHED (summarised; first 97% of the page).
- No file vs LLM-written file vs developer-written file; Claude Code (Sonnet 4.5), Codex, Qwen Code;
  SWE-bench Lite and a new 138-task set. **One run per task** ("We sample completions for each agent
  once").
- LLM-written files: success −0.5% and −2% (not significant), cost +20% and +23%. Developer-written:
  +2.4% (p = 0.21, not significant), cost up to +19%.
- Agents do follow the files: a tool named in the file was used about 1.6 times per task, versus
  under 0.01 when not named. So an instruction can change behaviour without changing the pass rate:
  **behaviour checks catch what a pass/fail score misses**.
- Recommendation: keep human-written files to what the README doesn't already say; "any attempts to
  improve performance should be rigorously evaluated before deployment."

### 5.2 Anthropic: "The new rules of context engineering for Claude 5 generation models"

- URL: https://claude.com/blog/the-new-rules-of-context-engineering-for-claude-5-generation-models
  (redirects to claude.dev)
- Status: FETCHED (summarised).
- "removed over 80% of Claude Code's system prompt for models like Claude Opus 5 and Claude Fable 5
  with no measurable loss on our coding evaluations." Method not described.
- "we were overconstraining Claude Code, both through our system prompt and in our CLAUDE.md files
  and skills." Skills: "Avoid making them overconstrained, except in highly important areas."
- Examples narrow the model: "giving examples actually constrains them to a certain exploration
  space."
- "Use progressive disclosure heavily" (move detail into skills loaded when needed). CLAUDE.md: "Avoid
  stating 'the obvious' things Claude should know by looking at your file system or your repo";
  "spend most of the tokens on gotchas".
- Points to `/doctor` to rightsize skills and CLAUDE.md.

### 5.3 "Opus 5: Delete your CLAUDE.md?" (Gábor Mészáros, reporails, DEV)

- URL: https://dev.to/reporails/opus-5-delete-your-claudemd-9ga
- Status: FETCHED (summarised).
- Reports Boris Cherny (YC interview, about 6:03) describing Anthropic's method as: "delete the
  entire system prompt and then you bring it back line by line". This is **add-back** (start empty,
  add lines), the opposite direction from leave-one-out. Second-hand; not checked against the video.
- Author's own numbers (30,000 repos; 27% of instruction text "does what it appears to do"; naming
  the exact thing a rule targets gives ~10.9x odds of compliance) come from his own analyser; not
  checked.

### 5.4 "We tested no CLAUDE.md on 12 projects" (DEV, olivia_craft)

- URL: https://dev.to/olivia_craft/we-tested-no-claudemd-on-12-projects-heres-exactly-where-it-broke-4bif
- Status: FETCHED (summarised). Anecdotal, no run counts or variance, author sells a product.
- "Write it the moment you correct the same mistake twice." Re-correction dropped "from 34% of PRs
  to 6%" with a file.

### 5.5 Seen as snippets only (including the plan's unvisited links)

- dev.to "More rules, worse results" (https://dev.to/anjanj/more-rules-worse-results-the-case-for-a-minimal-claudemd-1h2d): SNIPPET (plan). **The "Claude follows only about 150–200 instructions reliably" claim in the plan is unverified**; I found no primary source for it.
- thomas-wiegold.com "CLAUDE.md: helpful or expensive noise?": SNIPPET.
- MLflow skills post, alexop eval harness, eval-magic, nemadesumit "without an LLM judge": SNIPPET (plan's links, not opened).
- dikrana.dev agent evals, youcanbuildthings regression tests, ranjankumar setup testing, cc-plugin-eval (sjnims), jq transcript post: SNIPPET. One snippet: "Build regression tests for your Claude Code agents from their own past failures ... skip the nights when somebody's API was down."
- drona23 claude-token-efficient benchmark: SNIPPET; reports a published 63% token cut did not reproduce (−2% to −11%).
- yunbow DEV "200 lines in CLAUDE.md dropped code quality to 79%": SNIPPET.
- "Prompt Minimization" (arXiv 2609.31505), "How Much Prompt Is Enough?" (arXiv 2609.36289, few-shot minimisation), SPRIG (arXiv 2410.14826, system-prompt optimisation): SNIPPET.
- arXiv 2605.10039 (comments recording failed attempts): FETCH FAILED (PDF unreadable).
- LLMLingua (arXiv 2310.05736): not opened; token-level compression, a different technique.

## 6. What I looked for and did not find

- No published tool or paper that **mines user corrections from Claude Code sessions** and turns
  them into replayable tests. skill-retro grades sessions; evals-from-sessions builds tasks from
  sessions but with human selection and no correction detector; instruction-evals hand-writes
  lessons. Our miner is new work.
- No published per-sentence ablation of a SKILL.md with repeated runs and a stated margin. The arXiv
  paper is per-rule but likely one run per task; konomi-ablate gives the decision rule but no run
  count.
- No source that uses a length-matched filler control for instruction ablation.
