# Plan: a plugin that proves which words in a skill or CLAUDE.md earn their place

## Context

Our skills and CLAUDE.md files keep growing (global CLAUDE.md: 492 lines, hifth's: 315). Nobody has
tested whether each sentence changes what Claude does. The only trimming tool we have,
`~/.claude/skills/condense-skill`, works by judgement, and `skill-manager`'s `evaluate-skill`
scores a skill against a fixed checklist without ever running it.

The owner wants something that:
1. reads past sessions (`~/.claude/projects/<repo-dir>/*.jsonl`) to learn how each skill really gets
   invoked, what was expected, and what the owner corrected afterwards;
2. turns that into repeatable tests;
3. uses those tests to cut or shorten skills and CLAUDE.md rules one sentence at a time, with
   evidence for each cut.

The work serves no hifth goal. It is marketplace tooling the owner asked for directly.

**The runner is `claude -p` with our own test set and our own judging rules (owner's call,
2026-12-06).** Claude Code's built-in `claude plugin eval` was weighed and passed over:
- it compares only "with the plugin" against "without it", never two versions of one skill;
- each run starts clean, so it never reads a CLAUDE.md, which is half of what we are testing;
- (Corrected by the research check: it *can* replay a saved conversation through `history_file`, and could compare two versions by running twice. Never reading a CLAUDE.md is the reason that holds, and it is enough.)

`claude -p` is the ordinary headless way to run Claude Code, and the house already uses it.
`CLAUDE_BASE` in `plugins/development-manager/skills/review-prs/scripts/review.py:62` runs
`claude -p --output-format json --no-session-persistence …`. With it we control everything the
built-in runner hides:
- **the working folder**, so a temporary folder can hold the CLAUDE.md variant being tested;
- **the plugin folder** (`--plugin-dir`), pointed at the original skill or at a trimmed copy;
- **the settings** (`--setting-sources`), so the user's real `~/.claude/CLAUDE.md` stays out
  unless a test wants it;
- **a second turn** (`--resume <session-id>`), so a correction can be replayed as a real follow-up.

We write the session mining, the runner, the judge and the cutting loop.

## Who else does this (checked 2026-12-06; full sources in [research/consolidated.md](research/consolidated.md))

| reference | what it shows | what we take from it |
|---|---|---|
| [arXiv 2604.11088](https://arxiv.org/html/2604.11088): per-rule ablation of 18 CLAUDE.md rules | 11 of the 18 rules had no measurable effect. "Don't" rules leaned helpful and 4 "do" rules leaned harmful, but the pattern fades at a stricter threshold, and no single rule's result holds up once you account for testing 18 at once. There was no same-length placeholder. | It shows most rules may do nothing, but its numbers are thin. Use the "don't" versus "do" split only to decide what to test first. The same-length placeholder is our own addition. |
| [Anthropic: improving skill-creator](https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills) | Skill evals and a benchmark mode. Its blind comparison agent is told ties should be rare, so it can't judge a cut that changes nothing. It tests skill bodies with subagents, and uses `claude -p` only to test when a skill fires and to rewrite its description. Licence: Apache 2.0. | Copy how it reads `claude -p` output and its trigger-tuning loop. Adapt its grader rules into `judge-guide.md`. Don't use its comparison agent to decide cuts. |
| [agentskills.io: evaluating skills](https://agentskills.io/skill-creation/evaluating-skills) | Pass or fail per expectation, with evidence. Blind side-by-side of two skill versions. | Use the same shape for our judge's answers. |
| [skill-retro (alirezarezvani)](https://alirezarezvani.github.io/claude-skills/skills/engineering/skill-retro/) | Grades skills from local Claude Code session logs against a rubric. | The nearest thing to `mine-skill-cases`. Read it before writing ours. |
| [MLflow: testing skills](https://www.mlflow.org/blog/evaluating-skills-mlflow), [alexop: eval harness with bun + claude -p](https://alexop.dev/posts/build-your-own-eval-harness-bun-claude-p/), [eval-magic](https://docs.rs/crate/eval-magic/0.4.1) | `claude -p` runners: free checks first, an LLM judge only where code can't decide. | Confirms the runner design. |
| [Testing a skill without an LLM judge](https://medium.com/@nemadesumit/how-to-test-any-claude-code-skill-without-an-llm-judge-3da402de7146) | Argues for free checks only. | The judge's own tests keep it honest. |
| Practitioner posts: [less is more for CLAUDE.md](https://dev.to/anjanj/more-rules-worse-results-the-case-for-a-minimal-claudemd-1h2d), [no CLAUDE.md on 12 projects](https://dev.to/olivia_craft/we-tested-no-claudemd-on-12-projects-heres-exactly-where-it-broke-4bif), [CLAUDE.md: helpful or noise?](https://thomas-wiegold.com/blog/claude-md-helpful-or-expensive-noise/) | Rules written after a real failure count. Generic advice adds little. | A source for the free first pass, which flags rules Claude already follows unprompted. |
| [LLMLingua](https://arxiv.org/html/2310.05736v2) | Shortens prompts by dropping tokens, not whole rules. | Different technique. Mention it in the post as the contrast. |

**This search decides the design, so it gets the house check** (global CLAUDE.md, "two researchers,
then a checker"):
- Two fresh agents work the same question independently, each in its own worktree of the
  marketplace repo, under `plugins/trim-manager/docs/research/`.
- One checker agent reopens the sources behind the claims the design rests on, the arXiv paper and
  skill-creator's comparison method first.
- The checker writes the combined page that the plan and the post link to.

## What we build

A new plugin, **`trim-manager`**, in `../oeid-claude-plugin-marketplace/plugins/trim-manager/`.
The name follows the house `<domain>-manager` rule. Its skills are verbs, as the marketplace
CLAUDE.md requires (lines 78–185).

```mermaid
flowchart LR
  L[session logs] -->|mine-skill-cases| C[cases per skill<br/>repo's .claude/data/trim-manager/]
  C -->|write-evals| E[eval set: cases.jsonl<br/>prompt, follow-ups, expectations]
  S[SKILL.md or CLAUDE.md] -->|weigh-sentences| V[variants: sentence cut / reworded]
  E --> R[run_eval.py: claude -p<br/>original vs each variant, N runs]
  V --> R
  R --> J[judge.py: claude -p + judge-guide.md<br/>one verdict per expectation]
  J -->|compare_runs.py| P[report + proposed diff<br/>owner approves in a PR]
```

### Skills

| skill | what it does |
|---|---|
| `introduce` | Required in every plugin. Says what the plugin is for and points to the others. |
| `mine-skill-cases` | The "retro". It scans one repo's sessions for each skill invocation, plus the prompt before it and the owner's next few messages after it. A batch agent turns each one into a case: how it was asked, what was expected, what was corrected. |
| `write-evals` | Turns mined cases into our own test set, `cases.jsonl`, one line per case: the prompt that started it, any follow-up messages (a correction is replayed as a real second turn), and a list of expectations. An expectation is one of three kinds. **Fired**: the skill was called, read off the run's JSON trace for free. **Exact**: some text must or must not appear, checked by a regex for free. **Judged**: something only a reader can tell, sent to the judge. Each correction becomes a "does not do X" expectation. |
| `weigh-sentences` | The A/B engine, shared by the next two skills. It splits a document into units (a section, then the sentences inside it), builds one variant per unit with that unit cut and one with it reworded shorter, runs the suite on each, and labels each unit **needed**, **not needed**, **shorter works**, **can't tell** (the results are too noisy to decide) or **untested** (no case exercises it), with the score change behind the label. |
| `trim-skill` | Runs `weigh-sentences` on one SKILL.md, using that skill's mined cases. Output: a report and a proposed diff. |
| `trim-claude-md` | The same for a CLAUDE.md. Each variant is written as the real CLAUDE.md file in the temporary folder the run works in, so Claude reads it exactly as it would in a real session. Many rules already say where they came from ("Omar, 2026-11-28: …"). Those origin stories seed one case per rule, beside the cases mined from sessions. |

### Scripts (in each skill's own `scripts/` folder, Python stdlib only, as the house does)

- `mine_cases.py prepare|merge --project-dir <dir> [--skill <name>] [--since <date>]`. Streams the
  logs: 6.6 GB for hifth, so nothing gets loaded whole. It keeps a cursor so reruns read only new
  sessions.
  - **Reused, by copy, since nothing is packaged for import:** `typed_in_log`, plus its check that
    the log format hasn't changed, and `as_typed`/`COMMAND_NAME` from
    `plugins/intent-manager/scripts/intent.py:1426,1587`; `is_human`/`blocks` from
    `plugins/skill-manager/skills/manage-claude-config/find-provenance/scripts/transcript_grep.py`.
  - **New logic, since no existing parser does this:**
    - spot a `tool_use` with `name:"Skill"` and read `input.skill`;
    - spot slash-typed skills (`<command-name>` rows), telling them apart from built-in commands by
      checking against the list of installed skills;
    - link each invocation to the human turns after it;
    - flag likely corrections: an interrupt, "no", "why", "instead", "don't", a refusal of the
      tool call.
  - It follows the house batch pattern (prepare, then an agent, then merge), the same shape
    `intent asks` uses.
- `agents/case-writer.md`: reads one batch and writes cases in plain words. It paraphrases and
  never copies raw transcript text. This matters because hifth sessions can contain held text.
- `run_eval.py --cases <cases.jsonl> --plugin-dir <dir> [--claude-md <file>] --runs 2 --out <dir>`
  runs one version against the test set:
  - each run gets a fresh temporary folder, holding the CLAUDE.md variant when one is given;
  - it calls `claude -p --output-format stream-json --verbose --setting-sources project --plugin-dir <dir>`,
    and replays follow-ups with `--resume`;
  - it saves each trace and writes `results.jsonl`;
  - it runs several cases at once, with a cap.
- `judge.py`: one `claude -p` call per judged expectation, with a JSON schema for the answer
  (`{verdict: met|not_met|unclear, quote, reason}`). It reads its rules from **`judge-guide.md`**,
  a file kept beside the skill, so the judging rules can improve without the code changing:
  - judge only the one expectation, against the trace;
  - quote the evidence;
  - say "unclear" rather than guess;
  - ignore wording and style unless the expectation is about them.

  Each verdict is cached by trace and expectation, so a rerun never judges the same thing twice.
- `build_variants.py` builds the variants. `compare_runs.py --a <results> --b <results>` compares
  them case by case and expectation by expectation. A unit is marked "not needed" only when the
  variant scores within a set margin of the original over ≥3 runs.
- Logs in the `ev=` shape, with a cost line per run (dollars and minutes) and a note on whether
  its result was used.

### Where the data lives

- Cases mined from a repo live in that repo, under `.claude/data/trim-manager/`, following the
  owner's rule that plugin code and repo data stay apart. They are never in the marketplace, which
  can go public.
- An eval suite for a marketplace skill holds only made-up example text.

### Keeping the run count, and the bill, down

Cutting every sentence of a 492-line file one at a time would take thousands of runs. So:
1. **A free first pass with no runs.** Run `/doctor prompt-audit`, which is built in and finds outdated or conflicting instructions. Then an LLM reads the document and flags sentences that repeat
   another sentence or state something Claude does by default. These go to the front of the queue.
2. **Coarse to fine.** Test whole sections first, and split a section into sentences only when
   cutting it moves the score.
3. **A small suite.** Each skill gets its 5–10 most telling cases, the ones that hold corrections
   first, 15–20 cases in all, with about 5 held back for the final check. Corrections are checked on the first reply ("does not do X"), since that is what the skill should prevent. Replaying a correction as a second turn tests whether Claude recovers once told, a separate and optional question. Screening is 3 runs per case. The judge runs on a cheaper model (`--model`). The model under test is
   the one the owner works with.
4. **The original is run once.** Its results are cached by a hash of the document, the test set
   and the model, and reused for every variant.
5. Before a large run, print the expected number of runs and the cost, then go ahead.
   `--max-budget-usd` caps each call, and the runner stops once the total reported in the JSON output reaches the cap.

### Batching the cuts: test many at once, split only where it breaks

Testing sentences one at a time costs one suite per sentence. It also misses pairs that say the
same thing: cut either one and nothing breaks, cut both and something does. The ordinary answer is
**delta debugging** (Zeller's *ddmin*, the method behind test-case reducers like C-Reduce): cut a
big chunk, keep the cut if the tests still pass, and split the chunk in half only when they fail.

```mermaid
flowchart TD
  A[0. measure noise: original vs itself, 2×] --> B[1. drop cases that pass with the whole document removed]
  B --> C[2. try shortened rewrites of the whole document: 25% / 50% / 75% shorter]
  C -->|shortest one that passes| D[3. split by structure:<br/>cut a whole section]
  D -->|still passes| K[keep the cut, move on]
  D -->|fails| E[cut half the section]
  E -->|fails| F[quarter … down to one sentence]
  F --> G[needed]
  K --> H[4. all kept cuts together:<br/>3 runs + held-back cases]
  E -->|passes| K
  H -->|passes| P[one diff, one PR]
  H -->|fails| D
```

- **Step 1** shrinks the test set. A case that passes with no document at all tests nothing in
  the document.
- **Step 2** starts from the boldest cut, since a whole document rewritten shorter needs one
  suite, not forty. Delta debugging then works on what's left.
- **Step 3** splits by the document's own sections and paragraphs, not blind halves. A rule and
  its reason are cut together or kept together.
- **Each cut is screened at 2 runs per case; the final combined cut is checked at 3.** One
  final check per document, not one per sentence. (Owner, 2026-12-07: keep testing cost-effective,
  2–3 runs, not 20–30. The research suggested 10 for the final check.) What 2–3 runs can't rule
  out is covered differently: a case counts only once its drop repeats across runs, the held-back
  cases join the final check, and the tool cuts nothing itself. The owner reads the diff and
  merges it, and a rule that turns out to be needed is put back.
- **A sentence no case tests is labelled "untested", never "not needed".** It goes into the
  report as a gap in the test set, and is not cut.
- **Sentences about secrets, held text or privacy are never cut automatically.** They appear in
  the report only.

**What it saves.** The saving depends on how much of the document is padding. Take a 40-sentence
skill and a suite of 10 cases:

| | if 30 of 40 sentences can go | if only 5 of 40 can go |
|---|---|---|
| one at a time, each cut confirmed | 40 suites + 30 confirmations | 40 suites + 5 confirmations |
| batched | about 8–15 suites + 1 confirmation | about 25–40 suites + 1 confirmation |

Batching wins big on padded documents and roughly breaks even on tight ones. In the worst case
it costs about double going one at a time, because every failed half-cut is a wasted suite.
The flow above splits by the document's own sections, which makes it hierarchical delta
debugging. Textbook ddmin's worst case is far worse: about n² tests, or 1,720 for 40 sentences.
ddmin also assumes a test gives the same answer every time, which ours don't, so the final
10-run check of all cuts together stays. So when the first pass over the sections finds most of them needed, it switches to one
sentence at a time. Cases run side by side with a cap on how many at once, which saves
waiting time but not money.

### What it never does

It never edits a skill or a CLAUDE.md in place. Output is a report plus a diff on a branch. The
owner merges the PR, since global CLAUDE.md and shared skills are shared state.

## Build order

0. **Research, checked.** Two researchers and a checker, as above. Read skill-creator's own
   files (its blind comparison agent, its trigger loop), then decide what to reuse and what to
   write.
1. **Quick experiments on how `claude -p` behaves (an hour), written to
   `docs/issues/claude-p-runner-facts.md`.**
   - Does a run in a temporary folder read that folder's CLAUDE.md, and does
     `--setting-sources project` keep the user's own `~/.claude/CLAUDE.md` out?
   - Does `--plugin-dir` load a trimmed copy of a skill in place of the installed one, or do both
     load?
   - Does `--resume` work alongside `--no-session-persistence`? If not, keep the session and delete
     it afterwards.
   - Where do Skill calls and the cost show up in the stream-json output?
2. Set up the plugin (`manage-plugins`, `plugin.json`, the marketplace entry, `introduce`), then
   `make validate-plugin PLUGIN=trim-manager`.
3. `mine_cases.py` with tests against small invented log files (every record shape above), then
   one real run on hifth: count the invocations per skill and the share that have corrections.
4. `write-evals` and the case-writer agent, then a first suite for one heavily used hifth skill.
5. `run_eval.py`, `judge.py` with `judge-guide.md`, then `weigh-sentences`, `compare_runs.py` and
   `trim-skill`, run end to end on that one skill.
6. `trim-claude-md`, then a section-level pass over the global CLAUDE.md.
7. Add a `make test-trim-manager` target, run `make version-bump`, open a PR to the marketplace. Retire
   `condense-skill` into a pointer to `trim-skill`, or keep it as the free first pass.
8. **A post with the `plan-genuine-engagement-hub` session.** Once the first real report exists:
   - send that session one message with the technique in plain words (mine past sessions into
     tests, then cut each sentence and keep only what moves the score), the before-and-after numbers
     from the trimmed skill, the checked reference page, and what we found that others haven't
     published (corrections replayed as real second turns; rules that cite their own origin
     story becoming their own tests);
   - that session owns drafting and posting. This session answers its questions and supplies
     figures.
   - Send nothing before there are real numbers; a post with no result is an announcement.
   - Examples in the post are made up, never hifth text or transcripts.

## How we know it works

- Unit tests: `make test-trim-manager` covers the parser on invented logs (human prompt, Skill
  tool_use, slash command, built-in command that must be skipped, interrupt, changed format, which
  must fail loudly) and `compare_runs.py` on two invented result files.
- **Testing the judge.** A small set of invented traces with known answers, some meeting an
  expectation, some not, some unclear. The judge must agree with the known answers before its
  verdicts are trusted. This set is how a change to `judge-guide.md` gets checked.
- **A planted test.** Add a clearly useless sentence to a copy of a skill, plus a sentence a case
  depends on. The run must label the first "not needed" and the second "needed". If it can't tell
  them apart, its verdicts mean nothing.
- **Same input, same answer.** Run the same variant twice. The labels must agree, or the margin is
  too tight.
- One real report: one hifth skill trimmed, with the score before and after, the line count before
  and after, and the cost of the run, shown to the owner as a PR.

## Built so far, and what is still open (2026-12-06, updated 2026-12-09)

Built and tested: mining (`mine_cases.py`), cases (`write_evals.py` + the case-writer agent),
the runner and judge (`run_eval.py`, `judge.py`, with the judge passing 8 of 8 known answers on
haiku), the batched cut (`units.py`, `weigh.py`), origin-story cases (`origin_cases.py`). What the
real runs changed is in `docs/issues/`.

Built after the first list:
- **Shortened rewrites** (2026-12-07): built per part, not for the whole document. `--reword`
  tries one shorter wording of each part that tested as needed, keeps it only if that part's own
  cases still pass, then checks all kept wordings together with the cuts. The whole-document
  rewrite (step 2) is not built: one rewrite of a 500-line file can't say which instruction it
  lost.
- **Several repos at once** (2026-12-07): `read` takes `--project-dir` more than once and tags
  each use with its project folder.

Done since: the global CLAUDE.md section pass ran and its proven cuts were applied (2026-12-08,
done #8, [first-claude-md-trim](issues/first-claude-md-trim.md)), followed by per-rule tests and
clash checks (done #17, #40 to #43, #46). Nothing in this plan is still open; the one thing deliberately not built is the whole-document
rewrite above.
