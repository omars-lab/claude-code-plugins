# Researcher B: sources

Question: how do others test whether each sentence of an agent's instructions changes its behaviour,
trim the ones that don't, and build those tests from real past sessions?

Searched 2026-12-06, from scratch. Researcher A's files were not read.

**How each source was read.** There are three levels:

- **RAW**: the page or file text came back whole, and I read it myself. The quotes are the source's
  own words.
- **SUMMARY**: the page was fetched, but a small helper model read it and answered my questions. The
  quotes it returned are relayed, not checked against the page. A note says when only the abstract
  was read, or when the page was cut at 100,000 characters.
- **SNIPPET**: seen only in a search result. Not opened.

RAW and SUMMARY both count as **FETCHED** in the sense the task asked for.

**Terms used below:**
- **Ablation**: removing a part and measuring the change.
- **Power**: the chance a test notices a real effect of a given size.
- **McNemar / Fisher / Cochran's Q**: standard tests for pass/fail counts.
- **Bayes factor**: how strongly the data favour "no effect" over "an effect". Below 0.1 is strong support for no effect.
- **Odds ratio**: a multiplier on the odds of passing.
- **Shapley**: a segment's effect averaged over many random combinations of the other segments.
- **LASSO**: a regression that picks out the few segments that matter.
- **Pareto set**: the candidates that no other candidate beats on every example.
- **Cosine similarity**: closeness of two texts' meaning vectors, from 0 to 1.
- **Position bias**: a judge preferring whichever answer is shown first (or second).

---

## 1. Studies that remove rules one at a time

**Leave-one-out** means removing one piece, rerunning, and seeing whether the score moves.

### Guardrails Beat Guidance (Zhang et al., AWS + HSBC), arXiv 2604.11088v2. SUMMARY (whole page)
https://arxiv.org/html/2604.11088
- Setup: Claude Code with Opus 4.6 on SWE-bench Verified. All 500 tasks were screened with 3 runs
  each. Only 58 "discriminative" tasks were kept, meaning tasks that pass 30–70% of the time with no
  rules. Over 5,000 runs cost about $2,000.
- Per-rule ablation (Exp. 4a): the full 18-rule set (65.7% on 35 tasks) was the reference, and each
  rule was removed in turn. A rule was **shaping** if removing it dropped the score by more than
  5 points, **distorting** if removing it raised the score by more than 5 points, and **inert**
  otherwise. Result: **3 shaping, 4 distorting, 11 inert.**
- Polarity: "every individually beneficial rule is a negative constraint" (Fisher p = 0.029). All 4
  distorting rules were positive directives.
- The strongest single rule ("do not refactor unrelated code") dropped the score 20 points when
  removed (McNemar p = 0.016), "would not survive correction for 18 comparisons". The authors say:
  "we present the polarity pattern, not the per-rule p-values, as the primary result."
- Content control: **no same-length placeholder.** It compared random, shuffled, mismatched-domain
  and unconverted rule files. Random rules scored 63.8%, the same as curated ones. "rules help
  primarily through context priming rather than specific behavioral instruction."
- Rule count: "pass rates remain stable across rule counts from 0 to 50."
- Interactions (4c): 3 of 5 rule pairs were roughly additive. 2 were not, with a maximum error of
  22.9 points.
- Power: at n = 35–58 tasks, the study can only detect paired effects of about 15 points. Running
  the no-rule baseline again matched itself only 88.2% of the time, and the baseline differed
  between experiments (50.0% vs 60.3%).
- The 5-point threshold was tested for sensitivity. The polarity finding holds at 3 and 5 points,
  weakens at 7 (p = 0.067) and is gone at 10 (p = 0.25).
- "Single-vendor, single-model, single-benchmark."

### Instruction Adherence in Coding Agent Configuration Files (McMillan), arXiv 2605.10039. SUMMARY (abstract page)
https://arxiv.org/abs/2605.10039
- 1,650 Claude Code CLI sessions, 16,050 function-level observations, mostly Sonnet 4.6. It varied
  file size, where the instruction sits, how the file is structured, and conflicts.
- "None of the four structural variables or three two-way interactions produces a detectable
  contrast." The no-effect results for size and conflicts are backed by Bayes factors (BF10 between
  0.05 and 0.10). Position and structure are only "failures to reject".
- Largest effect: compliance falls as the session goes on. Each extra function generated gives about
  5.6% lower odds of compliance (OR = 0.944). "non-monotonic", and the effect was "identified during
  analysis rather than pre-specified."

### Do Context Files Help Coding Agents? (Khatri), arXiv 2607.27250. SUMMARY (alphaxiv abstract page)
https://www.alphaxiv.org/abs/2607.27250 (also REALM 2026: https://aclanthology.org/2026.realm-1.5/, SNIPPET)
- Claude Code (Sonnet 4.6) and Codex CLI. 17 tasks from merged PRs, 3 repeats per cell, 288 runs.
- Claude: "53.3% (24/45) with NONE, 55.6% (25/45) with ALWAYS ON, and 55.6% (25/45) with SELECTIVE."
- Minimum detectable effect: "over 30 points" at 45 runs per arm. "Most tasks sit at zero or one,
  which leaves little room for a change to show up."

### Evaluating AGENTS.md (Gloaguen, Mündler, Müller, Raychev, Vechev), arXiv 2602.11988v1. SUMMARY
https://arxiv.org/html/2602.11988v1
- "context files tend to _reduce_ task success rates compared to providing no repository context",
  "while also _increasing inference cost_ by over 20%."
- Developer-written files: "only marginally improve performance" (about +4%). LLM-written files: "a
  small negative effect" (about −3%).
- Advice: include "only minimal requirements (e.g., specific tooling to use with this repository)."
- **Version flag:** the ICLR 2026 listing (https://iclr.cc/virtual/2026/10018749, SNIPPET) reportedly
  says "no improvement" rather than "reduce". Check which version you cite.

### How Many Instructions Can LLMs Follow at Once? / IFScale (Jaroslawicz et al.), arXiv 2507.11538. SNIPPET
https://arxiv.org/abs/2507.11538
- "even the best frontier models only achieve 68% accuracy at the max density of 500 instructions",
  plus a "bias towards earlier instructions". Averaged over 5 runs.
- The widely repeated claim that models reliably follow "150–200 instructions" is pinned on this
  paper by blogs (for example https://dev.to/nishilbhave/claudemd-best-practices-the-complete-2026-guide-435j,
  SNIPPET). I found **no primary source for that number.** HumanLayer's post
  (https://www.humanlayer.dev/blog/writing-a-good-claude-md, SNIPPET) did not show it in its snippet.

### Prompt-span leave-one-out / add-one-in for safety prompts, CEUR Vol-4189 paper 6. SNIPPET
https://ceur-ws.org/Vol-4189/paper6.pdf
- The search snippet says it treats each sentence-level span of a system prompt as a unit. It uses
  "Leave-One-Out (LOO) to assess the riskiness of existing specifications and Add-One-In (AOI) to
  measure the utility of proposed additions". A follow-up search did not find the paper. **Existence
  unconfirmed.**

### Surrogate Fidelity (arXiv 2606.32008). SNIPPET
https://arxiv.org/pdf/2606.32008
- Sentence-level ablation agreed better than word-level ablation (.451 vs .168).

---

## 2. Shortening prompts by measuring each segment

### ProCut (Xu, Li, Chen, Wang; LinkedIn), EMNLP 2025 Industry, arXiv 2508.02053v2. SUMMARY (cut at 100k chars)
https://arxiv.org/html/2508.02053v2
- Splits a prompt into segments, "typically contiguous sentences or paragraphs", scores each one by
  its effect on the task, and drops the low-value ones.
- It compares Shapley values, leave-one-out (LOO), LASSO, greedy forward selection, and an
  "LLM-as-Ranker". **Shapley** averages a segment's effect over many random subsets of the others,
  so it accounts for overlap. LOO "measures the performance drop when a single segment is removed".
- Cost: LOO takes about M calls (one per segment). Shapley takes up to 2^M. The LLM-driven variant is
  "constant-call" (2 or 4 masks tested) and cuts latency by 52% compared with LOO at near-equal
  fidelity.
- Results: on GPT-4.1 mini, prompts compressed by 25/50/75% averaged about 0.75 against 0.817 for
  the uncompressed prompt. Random cutting averaged 0.343.
- **Inconsistency flag:** the abstract says 78% production token reduction and "up to 62%" gains.
  The body says 73% and 84%, and the conclusion calls 62% an "average".
- Limits: "Assumes a reliable, directional evaluation metric."

### SkillReducer (Gao, Li, Yuan, Ji, Ma, Wang), arXiv 2603.29919. SUMMARY (abstract only)
https://arxiv.org/abs/2603.29919
- An empirical study of 55,315 public skills, evaluated on 600 skills and SkillsBench.
- "48% description compression and 39% body compression", functional quality up "2.8%", mean
  retention 0.965 across 5 models.
- "a less-is-more effect where removing non-essential content reduces distraction in the context
  window." It uses delta debugging for descriptions, and a taxonomy plus progressive disclosure for
  bodies. Whether it reruns agents to check the result is not stated in the abstract.

### GEPA (Agrawal et al.), arXiv 2507.19457v1. SUMMARY (cut at 100k chars)
https://arxiv.org/html/2507.19457v1
- "prompts produced by GEPA and GEPA+Merge are up to 9.2×" shorter than MIPROv2's.
  "optimizers that achieve higher performance tend to produce shorter prompts."
- It reads traces: "GEPA uses an LLM to reflectively examine this information" and proposes new
  instructions.
- Pareto selection: it keeps every candidate that is best on at least one training example, and this
  "outperforms the SelectBestCandidate strategy by as much as 8.17%."
- **Version flag:** v1 and v2 report different gains over GRPO (search SNIPPET).

### promptmin (npm README). SUMMARY
https://cdn.jsdelivr.net/npm/promptmin@1.0.2/README.md
- A command-line tool that shrinks a prompt to the smallest version that still reproduces a failure.
  It uses **delta debugging** (ddmin: remove halves, then quarters, and so on, keeping any removal
  that preserves the behaviour).
- Granularity: `sections|blocks|sentences|lines`. Strategy: `ddmin` or `greedy`.
- Repeated runs: `--stability-mode strict --stability-n 3` or `kofn` (k of n), and `--confirm-final`
  checks the result again at the end.
- Protected text: `<!-- promptmin:keep -->` or `prompt.preserve` selectors.
- `--budget-runs` caps the number of runs.

### Delta debugging for LLM-integrated systems, ICSE 2026 SEIP. SNIPPET
https://conf.researchr.org/details/icse-2026/icse-2026-software-engineering-in-practice/5/Delta-Debugging-for-LLM-integrated-Systems
- Asks whether delta debugging can isolate the input fragments that cause unwanted outputs.
  SEDCoT (https://arxiv.org/pdf/2607.04092, SNIPPET) warns that a plain pass/fail check
  "over-reduces" when different causes produce the same failure.

### LLMLingua. Not reopened
Listed in the plan. It drops tokens rather than rules, so it is a different technique.

---

## 3. Run-to-run noise and how many runs you need

### On Randomness in Agentic Evals (Bjarnason, Silva, Monperrus; KTH), arXiv 2602.07150v2. SUMMARY
https://arxiv.org/html/2602.07150v2
- On SWE-bench Verified, a single run's pass rate swings by 2.2–6.0 points depending on which run you
  pick. "temperature 0 does not result in determinism." "trajectories diverge early".
- With 80% power and σ ≈ 1.5%, detecting a 2-point gain takes about 9 runs and a 1-point gain about
  36. **This is a 500-task benchmark.** The number does not carry over to a 10-case suite.
- It recommends reporting **pass@k** (passed at least once in k tries) alongside **pass^k** (passed
  in all k tries).

### Anthropic, "Demystifying evals for AI agents" (Jan 9, 2026). SUMMARY
https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
- "Because model outputs vary between runs, we run multiple trials to produce more consistent results."
- "it's often better to grade what the agent produced, not the path it took."
- "LLM-as-judge graders should be closely calibrated with human experts".
- "You won't know if your graders are working well unless you read the transcripts and grades from
  many trials."
- "20-50 simple tasks drawn from real failures is a great start."
- "Converting user-reported failures into test cases ensures your suite reflects actual usage".
- "give the LLM a way out, like providing an instruction to return "Unknown""
- It separates regression evals ("Does the agent still handle all the tasks it used to?") from
  capability evals.

### Quantifying sensitivity to spurious prompt features (Sclar et al.), arXiv 2310.11324. SUMMARY (abstract)
https://arxiv.org/abs/2310.11324
- "performance differences of up to 76 accuracy points" from formatting changes alone, measured on
  LLaMA-2-13B in few-shot settings. Recommends "reporting a range of performance across plausible
  prompt formats."

### Other run-count papers. SNIPPET
- SafeLLM4SE https://arxiv.org/pdf/2609.37294
- Beyond pass@1 https://arxiv.org/pdf/2603.29231
- A search summary (paper not identified) said a task passed on 19.3% of single tries but only 13.8%
  of five-try sequences. Unattributed; don't cite it.
- Identical Runs, Different Results https://arxiv.org/pdf/2609.33812

---

## 4. Using an LLM as the judge

### Judging LLM-as-a-judge with MT-Bench (Zheng et al.), arXiv 2306.05685. SUMMARY (abstract)
https://arxiv.org/abs/2306.05685
- GPT-4 as judge reaches "over 80% agreement" with humans, "the same level of agreement between
  humans". It names "position, verbosity, and self-enhancement biases".

### Judging the Judges: position bias (Shi et al.), arXiv 2406.07791v5. SUMMARY (cut at 100k chars)
https://arxiv.org/html/2406.07791v5
- **Position bias** means preferring whichever answer is shown first (or second). Position
  consistency is about 0.82 for strong judges and about 0.57 for weak ones.
- "as the answer quality gap enlarges, judges generally become more position consistent". Answers of
  similar quality are "difficult to judge, increasing the likelihood of position bias."
- Mitigations: drop the inconsistent judgments, or "regard inconsistency as a half-win or tie" after
  swapping the order.

### Reliability without Validity (Norman, Rivera, Hughes), arXiv 2606.19544. SUMMARY (abstract). **Withdrawn by arXiv admin**
https://arxiv.org/abs/2606.19544
- "high test--retest reliability (>0.95) coexists with severe position bias (>0.10)". "verbosity
  bias is small (<0.011)". Treat as unverified: the arXiv page says it was withdrawn for "research
  content quality standards".

### Judge calibration. SNIPPET
- MLflow, "LLM Judge Calibration" https://mlflow.org/articles/llm-judge-calibration/: use Cohen's
  kappa (agreement corrected for chance), measure how well humans agree with each other first, and
  note that a 50-item set gives a wide interval.
- Agreement metrics https://arxiv.org/html/2606.00093v1 and Judge's Verdict
  https://arxiv.org/html/2510.09738v1: a judge can correlate well and still be too harsh or too
  lenient across the board.

---

## 5. Anthropic guidance on skills and CLAUDE.md

### Skill authoring best practices. RAW
https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
- "Default assumption: Claude is already very smart. Only add context Claude doesn't already have.
  Challenge each piece of information: 'Does Claude really need this explanation?' … 'Does this
  paragraph justify its token cost?'"
- "Create evaluations BEFORE writing extensive documentation." Steps: identify gaps → "Build three
  scenarios" → baseline without the skill → "Write minimal instructions" → iterate.
- "There is not currently a built-in way to run these evaluations." (This page is older than
  `claude plugin eval`.)
- "Keep the SKILL.md body under 500 lines". "Test with all models you plan to use".
- Claude A / Claude B loop. "Ignored content: If Claude never accesses a bundled file, it might be
  unnecessary".
- Evaluation shape: `query`, `files`, `expected_behavior` (a list of plain-language expectations).

### Claude Code memory docs ("How Claude remembers your project"). RAW
https://code.claude.com/docs/en/memory
- "The more specific and concise your instructions, the more consistently Claude follows them."
- "**Size**: target under 200 lines per CLAUDE.md file. Longer files consume more context and reduce
  adherence."
- "Files over 200 lines consume more context and may reduce adherence." Claude Code warns at startup
  when a file is over the recommended length.
- **`/doctor prompt-audit`**: "Claude looks for problems such as instructions written for older
  models, references to files or commands that don't exist, and files that contradict each other.
  You get a report of findings with proposed edits". It covers CLAUDE.md, AGENTS.md, rules, skills,
  commands and subagents. Needs v2.1.283 or later; this machine has 2.1.337.
- For a rule that must always run: "write it as a hook instead."
- Project rules are skipped when `project` is left out of `--setting-sources`.

### Improving skill-creator (Anthropic blog, Mar 3, 2026). SUMMARY
https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills
- Evals, benchmark mode (pass rate, time, tokens), parallel agents with clean contexts, and blind
  comparators: "They judge outputs without knowing which is which".
- If the base model passes without the skill: "The skill isn't broken; it's just no longer
  necessary."
- No mention of variance or how many runs to do.

### agentskills.io, "Evaluating skill output quality". RAW
https://agentskills.io/skill-creation/evaluating-skills
- "Require concrete evidence for a PASS. Don't give the benefit of the doubt."
- "Remove or replace assertions that always pass in both configurations."
- "If pass rates plateau despite adding more rules, the skill may be over-constrained — try removing
  instructions and see if results hold or improve."
- "Standard deviation (`stddev`) is only meaningful with multiple runs per eval."
- "Tighten instructions when results are inconsistent across runs".

### `claude plugin eval` docs. RAW (read by grep over the saved page)
https://code.claude.com/docs/en/plugin-evals
- "each case runs three times by default." `runs` per case is 1–50.
- An `llm` grader passes when "A judge model votes PASS on the rubric in at least two of three
  votes."
- Free graders: `regex`, `tool_used`, `tool_order`, `file_exists`. "There are no custom-code
  graders."
- "Choose graders that give a stable signal": an llm verdict "differs more the longer the text it
  has to read". "If a case's `tool_used: Skill` grader passes but `Δ` is negative, suspect the judge
  before the plugin."
- Isolation: "Personal: your user settings file, hooks, `CLAUDE.md` files … are absent. Project: no
  `.claude/` directory, `CLAUDE.md`, or `.mcp.json` loads". **This confirms the plan's reason that it
  never reads a CLAUDE.md.**
- `context.history_file`: "A `.jsonl` transcript in the case directory to resume. The case's prompt
  becomes the next user turn." **This weakens the plan's reason that "a correction cannot be a real
  second message".**
- Comparison: built-in Δ (difference) is only with-plugin vs no-plugin. To compare two versions you
  would run the suite twice against two directories with `--ablation none` and diff the JSON. **This
  is possible, but not built in.**
- `execution.append_system_prompt` per case exists. It is not the same as loading a CLAUDE.md file.
- Changelog: https://claude.com/changelog/claude-plugin-eval (SNIPPET).

### Local `claude --help`, v2.1.337. RAW
- `--no-session-persistence`: "Don't save sessions to disk; they can't be resumed". **This conflicts
  with the plan's `--resume` alongside it.**
- `--max-budget-usd <amount>` exists (only with `--print`). The plan's `--max-cost-usd` is not a CLI
  flag.
- `--bare` skips hooks, plugin sync, auto-memory "and CLAUDE.md auto-discovery". It needs
  `ANTHROPIC_API_KEY` (no OAuth).
- `--setting-sources` takes `user, project, local`.
- `--exclude-dynamic-system-prompt-sections` moves the working folder, git status and similar
  per-machine details out of the system prompt.

---

## 6. Turning sessions and user corrections into tests

### Snowflake Cortex cookbook: agent feedback to evals. SUMMARY
https://docs.snowflake.com/developer-guide/cortex-ai-cookbook/agent-feedback-to-evals
- Signals: explicit thumbs-down, plus "implicit (rephrases)": a follow-up that re-asks the previous
  question.
- "Similarity is a pre-filter, not the decision". Then one LLM call per candidate, with a JSON
  schema, to confirm it and draft a self-contained eval question and ground-truth **criteria** (not
  exact answers). "The conversation goes in as a JSON document and the instructions tell the model to
  treat it as data."
- Don't copy figures from the agent's own answer. Bad outputs are kept as `invalid_llm_output`, not
  dropped. Near-duplicates are removed above cosine 0.92.
- "Drafts, not truth": `review_status` = draft, and a human checks each before use.

### Langfuse: user feedback to evaluation datasets. SUMMARY
https://langfuse.com/resources/engineering/user-feedback-to-evaluation-datasets.md
- "treat every negative rating as a candidate test case".
- "the observation output in these items is the answer the user disliked, so do not map it to the
  expected output."
- "read a sample before adding anything to a dataset", because "thumbs feedback skews toward unhappy
  users".
- Keep feedback-derived datasets separate, since they "drift with your traffic".

### skill-retro (alirezarezvani). SUMMARY
https://alirezarezvani.github.io/claude-skills/skills/engineering/skill-retro/
- "Scans Claude Code project-history JSONL and Codex rollouts" and "detects skill usage (`Skill`
  invocations, slash commands, SKILL.md paths)".
- Grades sessions on rubrics: "overall = 0.5·efficiency + 0.35·code_quality + 0.15·skill_coverage".
  "Never invent numeric scores — the aggregator derives them from labels."
- **It does not detect user corrections and does not write test cases.** It redacts transcripts and
  only edits skills after an explicit yes.

### alexop.dev: eval harness with bun + `claude -p`. SUMMARY
https://alexop.dev/posts/build-your-own-eval-harness-bun-claude-p/
- `claude -p … --output-format json`, reading `result`, `total_cost_usd` and `is_error`.
  `--permission-mode bypassPermissions`, plus `--max-budget-usd` per run (0.50 for the agent, 0.10
  for the judge). Each trial runs in a fresh temporary git repo.
- `vote(3, …)`: a strict majority passes, and a split is flagged `flaky`. Use 1 trial while
  iterating, 3 as a gate before release.
- Haiku as the judge. "Read the judge's raw output": a judge that misreads the transcript "inverts
  your gate". "Split two-part requirements into separate assertions". Write each case red first.
  Pair every should-fire case with a should-stay-quiet twin.

### Session-mining skills and tools. SNIPPET (not opened unless marked)
- session-feedback-analyzer (lanyasheng), SUMMARY of the listing page:
  https://www.skills.sh/lanyasheng/auto-improvement-orchestrator-skill/session-feedback-analyzer.
  "When a user corrects, redoes, reverts, or partially accepts AI output after a skill invocation,
  that signals a skill gap." It computes "per-skill correction rates". How it detects corrections is
  not shown.
- A mining skill flags "No,", "Don't", "Stop", "Why did you", "wrong", "incorrect":
  https://skillsmp.com/skills/sethdford-claude-code-teams-claude-skills-mine-transcripts-skill-md
- agent-improvement-loop: https://skillsmp.com/creators/cathrynlavery/agent-improvement-loop
- traceval (PyPI): the page fetch failed. Snippet: it compiles Langfuse, LangSmith or OpenTelemetry
  traces into YAML cases, a pytest harness and a judge rubric, and its regression cases "assert the
  failure does not recur". https://pypi.org/project/traceval/
- evalkeep: https://pypi.org/project/evalkeep/
- Microsoft Foundry traces-to-dataset:
  https://learn.microsoft.com/en-au/AZURE/foundry/observability/how-to/traces-to-dataset

### Plan-listed sources not reopened by me
MLflow skills blog, eval-magic, the Medium "without an LLM judge" post, and the three dev.to
CLAUDE.md posts. Not reopened; left for the checker.

---

## 7. Local skill-creator plugin. RAW (files read)
`~/.claude/plugins/cache/claude-plugins-official/skill-creator/unknown/skills/skill-creator/`.
Licence: Apache 2.0 (`LICENSE.txt`).

- `SKILL.md`: the with-skill vs old-skill workflow. "snapshot the skill (`cp -r …
  skill-snapshot/`)". "Keep the prompt lean. Remove things that aren't pulling their weight." "Read
  the transcripts, not just the final outputs".
- `agents/grader.md`: a PASS/FAIL per expectation with `text`, `passed` and `evidence`. "When
  uncertain: The burden of proof to pass is on the expectation." It critiques the eval itself: "An
  assertion that passed but would also pass for a clearly wrong output". "No partial credit". It has
  **no "unclear" verdict**: unclear counts as FAIL.
- `agents/comparator.md`: a blind A/B that scores both outputs on its own made-up rubric
  (content plus structure, 1–5). "Be decisive - ties should be rare."
- `agents/analyzer.md`: un-blinds the comparison afterwards and flags expectations that always pass
  in both versions, and high-variance evals.
- `scripts/run_eval.py`: the **trigger test only**. It writes a temporary
  `.claude/commands/<name>-skill-<uuid>.md` holding the description, runs
  `claude -p --output-format stream-json --verbose --include-partial-messages`, strips the
  `CLAUDECODE` environment variable so it can nest, and stops early on the first `tool_use`
  (Skill/Read naming the file). `runs_per_query=3`, `trigger_threshold=0.5`, run with a
  `ProcessPoolExecutor`.
- `scripts/run_loop.py`: holds back 40% of the cases (split by should-trigger). `SKILL.md` says it
  picks `best_description` "by test score rather than train score to avoid overfitting".
- `scripts/aggregate_benchmark.py`: per configuration, mean / stddev / min / max of pass rate, time
  and tokens, plus the difference. **No significance test and no interval.**
- `references/schemas.md`: schemas for evals.json, grading.json, benchmark.json, comparison.json and
  analysis.json.
- `eval-viewer/generate_review.py`: an HTML viewer for reviewing outputs and the benchmark, which
  writes feedback.json.
