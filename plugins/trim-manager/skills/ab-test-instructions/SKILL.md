---
name: ab-test-instructions
description: How to A/B test instructions given to Claude (a CLAUDE.md, a rule, a SKILL.md, an agent prompt) so the result can be trusted - which versions to compare, tests that can show a difference, fair runs, reading noise, and what to do with the answer (apply what is proven, ask about the rest). Use before comparing two versions of any agent instructions, when asked "does this rule change anything", "is the short version as good", "A/B test my CLAUDE.md / skill", "write a good instruction test", or when a comparison's numbers look odd.
---

# A/B test agent instructions

The other skills each run one part of this (writing tests, running them, cutting).
This page is the method they share; they point here instead of repeating it.

```mermaid
flowchart LR
  T[tests that can bite] --> P[check them:<br/>format, good answer passes]
  P --> R["run every version:<br/>none · current · candidate<br/>same tests, tools, runs"]
  R --> E{every version<br/>ran every test?}
  E -- no --> R
  E -- yes --> V[verdict per rule]
  V -->|proven| A[apply]
  V -->|not proven| Q[ask the person]
```

**When not to A/B test:** net-new functionality (a new section, step, script or skill that adds
something the instructions did not do before) lands without one, and is checked by running it for
real. The A/B test is for changes to behaviour that already exists: rewording, cutting or
reordering a rule, or changing a step's trigger or default.

## 1. Compare three versions, not two

- **No file**: what Claude does untold. Without it, "both versions pass" can't be told from
  "the rule does nothing".
- **Current**: the instructions as they are now (re-read them; a file edited since its last
  test run is a new version).
- **Candidate**: the shorter, reworded or rearranged one.

## 2. Tests that can show a difference

Written with `/trim-manager:write-evals`; its page has the details. In short:

- **Aim at what Claude wouldn't do untold.** A test the no-file version already passes shows
  nothing about the rule.
- **Give it its setting.** Put the files the prompt names in the case's `files`. Otherwise Claude
  rightly stops to ask, and never reaches the step the rule is about.
- **The setting mustn't pull the other way either.** A file in the test that sets its own
  convention (a tools README saying readers go in tools/) wins over the rule, rightly; and a task
  that standard tools already solve (base64, gunzip) can't show a rule about missing tools. A rule
  that scores 0 with every wording usually has a test like this.
- **Don't fight the rule, don't over-check.** A prompt asking for the opposite of the rule tests
  obedience to the person. A check that names what the rule doesn't fails runs that kept it.
- **Two or more tests per rule** before any verdict.
- **Check before paying:** `write_evals.py check` for the format, and `run_eval.py check-reply`
  to prove a reply that keeps the rule passes.

## 2b. First check the new wording says the rule

Before paying for behaviour runs on a shorter or reworded line, check that a clean session reads it
the way the full rule means it, and reword until it does. By hand: run
`claude -p --safe-mode --tools "" -- "<the line> — When does this apply, what would you do, and what would you not do?"`
(`--safe-mode` keeps your own CLAUDE.md out), compare the answer with the full rule, and put back
whatever it missed. It costs one short call per reading. A line that fails here
is reworded, not tested; a line that passes still has to pass the behaviour runs below.

## 3. Fair runs

- **The same tests, model, tools and runs for every version.** Allow the tools the rules are
  about: `--allow-tools Write Edit Bash Read`, plus `Agent` for rules about helper agents and
  `WebSearch WebFetch` for research rules. Refused tools make a rule look useless; rows count them
  as `blocked`, and a rule with many reads "couldn't test".
- **Runs stay in their folder.** The runner sandboxes commands and limits writes to the run
  folder, and raises `ev=outside_write` if anything gets out. A prompt about "my Mac" can't be
  shown in a folder: ask for the files in a project folder instead.
- **Every version runs every test.** Give each version a spending cap that covers the whole set.
  A version that stops at its cap (`ev=budget_stop`, exit 4) has run different tests, and its
  average can't be compared: a 0.63 against 0.60 gap once came only from that. Rerun the same
  command with a higher `--budget-usd`; finished runs are reused, so only the gaps cost.
  Before comparing, check that every version used the same cases file and that `runs_done` equals
  `runs_planned` on its `run_done` line. Size the cap from the cost of runs of
  these same tests (the `cost=` on `run_done`), not of older ones: tests with follow-up messages or
  agents cost two to three times as much, and a 67-test batch ran out at $40 per version twice.

## 4. Read it for what it can say

- **Per rule, not only the total.** A good total can hide one rule that broke.
- **Mind the noise.** At 2 runs a test, one flip moves it by 0.5. Call a difference only when it
  holds on 2+ tests and is 0.25 or more.
- **"Proven" means 5 runs a test.** Verdicts from 2 or 3 runs did not hold up: of 14 rules whose
  one line looked as good as the full text, 3 fell from 1.00 to about 0.5 when the combined file
  was checked, and the combined file scored 0.57 against 0.64. Rerun a rule's tests at 5 runs
  before applying its change.
- **Measure the noise floor in the same run.** Rules whose text is the same in both versions show
  how far two identical copies drift: at 5 runs a test ours drifted by up to 0.10. A drop no
  bigger than that is not evidence of a loss, and not evidence of none either: say so when asking.
- **Unscored and blocked runs are not passes or fails.** Fix the cause, then rerun them.
- **A rule that fails even with the full text** is not "does nothing": the test is at fault more
  often than the rule. Run `run_eval.py check-reply` on a reply that keeps the rule; if that fails,
  fix the check. If it passes, open the failing runs (the `trace` path on each row of
  `results.jsonl`) and look for refused tools, a missing file, or Claude stopping to ask.
- **Check the judge** once per new kind of check: `run_eval.py check-judge`.

## 5. Act on it: apply what is proven, ask about the rest

| verdict | what to do |
|---|---|
| needed, and the candidate keeps every test (or does better) | apply the candidate |
| Claude does it anyway (2+ tests pass as well with no file) | move it out to a "no longer needed" note kept outside the file, and keep its tests |
| candidate loses a test | ask: reword and retest, or keep it in full |
| small or unclear effect | ask: write more tests, keep, or move to memory |
| fails either way | troubleshoot first, then ask: reword once more, or a hook |
| untested, or changed since its tests ran | ask: write tests first, or keep it word for word |

- **Proven changes need no question** once the person has given a standing OK. Without one, show
  the proven list and ask once for the whole list, not rule by rule.
- **Everything not proven is asked**, in one AskUserQuestion per group, each option with what it
  costs and what it leads to. Never apply an unproven change, and never leave one unasked.
- **Before replacing the file,** back it up and test the applied version against the current one
  on the whole set (section 3). Replace it only if it scores at least as well.

## 6. Do two rules pull against each other?

When two rules could pull opposite ways ("spend what the task needs" and "don't waste runs"; "fix
it now" and "ask at a one-way door"), run both rules' tests on three files: the full file, the
file without rule A, and the file without rule B. Five runs each, as in section 4.

- **A clash** shows as one rule's tests scoring *higher* once the other rule is taken out. Then
  reword the pair so each says when it gives way to the other, and test that wording.
- **No clash** means removing either rule raises nothing. Note it and move on.
- A rule whose tests score 0 in all three files can't show a clash. Fix its tests first (section 2).

First use, 2026-12-08: the spend and waste rules don't clash (full file 0.91, without waste 0.72,
without spend 0.58).

## Scripts — when to use each

The scripts live in other skills of this plugin. The rows with no script are done by hand.

| script | what it does | when | command |
|---|---|---|---|
| `write_evals.py check` | refuses a malformed test file; warns about prompts a folder can't hold | before any run | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/write-evals/scripts/write_evals.py check --cases <file>` |
| `run_eval.py check-reply` | scores a reply you wrote that keeps the rule; exit 1 means the check is too strict | for each new test | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py check-reply --cases <file> --case <id> --reply <txt> [--tools <json>]` |
| by hand | a clean session reads each line; reword until it covers the full rule | before any behaviour run on a new line | the `claude -p --safe-mode` call in section 2b |
| `run_eval.py run` | runs one version on the tests | once per version | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/run_eval.py run --cases <file> --claude-md <file> [--extra-files <dir>] --allow-tools … --runs 2 --budget-usd <n> --out <dir>` |
| `prove_bare.py` | plants codewords in a CLAUDE.md, a memory note, a skill and a file outside the folder, and checks that a bare, walled run finds none while a normal one finds them all | before trusting any run made with `--mode bare-match --walls`, and after a Claude Code update | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/weigh-sentences/scripts/prove_bare.py --model <model>` |
| `run_eval.py run --walls --kit … --effort …` | runs tasks whose answer is a file (a drawing, a program): keeps the files, scores them with a command, hides the rest of the Mac | the thing under test makes something, or must not see your code | the top of `run_eval.py` lists the options and the case fields |
| by hand | per-rule verdicts: average each version's `score` over the cases that guard a rule (find them in the cases file, where an expectation's `protects` names the rule; match by case id) | after every version finished | compare the `results.jsonl` in each version's `--out` folder |
| by hand | a copy of the file with only the proven rules changed | section 5 | edit the copy, then `diff <file> <copy>` to check nothing else moved |
| by hand | why a rule's runs failed (test or rule) | a rule fails even with the file | `run_eval.py check-reply` (above), then read the failing runs' `trace` files (section 4) |
