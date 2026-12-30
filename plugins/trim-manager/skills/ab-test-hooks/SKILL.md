---
name: ab-test-hooks
description: A/B test a Claude Code hook to prove it changes what Claude does - run the same task with no hook, the current hook and a candidate, and count for each whether the hook fired, whether its message reached Claude, and whether the job it exists for got done. Also measures a hook's real effect from past session logs. Use when asked "does this hook work", "is Claude ignoring my hook", "test my hook", "A/B test a hook", "why didn't the reminder fire", "make the hook actually block", before rewiring a hook (Stop vs PostToolUse, remind vs block), or when a post or doc claims a hook changes behaviour. For CLAUDE.md lines, skills and agent prompts use ab-test-instructions.
---

# A/B test a hook

A hook can run every time and still change nothing. Two ways it fails, both seen in real logs:

- **It never reaches Claude.** A Stop hook that prints a reminder and exits 0 shows its output only in the
  transcript view. Claude never reads it. (A living-docs reminder fired 478 times over five months this
  way, and Claude saw none of them.)
- **It reaches Claude and is ignored.** A PostToolUse hook that exits 2 does reach Claude, but mid-task
  Claude may note it and carry on with what it was doing. (A docs check fired 15 times; Claude fixed the
  docs after none of them.)

So "the hook ran" proves nothing. The question is the one `ab-test-instructions` asks of a CLAUDE.md line:
does Claude do the job more often with it than without it? Read that page's method; this one only adds
what is different for hooks.

## 1. Check the hook in the real logs first

Before building a test, look at what the hook has done. It's free.

Session logs are in `~/.claude/projects/`. List the ones that hold the hook's message with
`grep -rlF --include='*.jsonl' "<a few words only the hook prints>" ~/.claude/projects`. In each, find the
message and read on to the next thing the person typed: did Claude edit the right file in between? Count
how often it fired and how often the fix followed. Zero fixes out of many firings means the test below is
worth running; check whether the message is even shown to Claude (section 3) before anything else.

**Better: have the hook log its own verdict.** A hook knows what it found and what it decided;
the session log only shows what came after. Write one line per decision to a log, such as
`ev=docs_hook result=blocked|fixed|released|unchecked|ok`.
For "did the block lead to a fix", the hook must check again on the second stop: a session that is
let through after a block is not proof by itself, since a hook that can't loop always lets that stop
through. `fixed` (the named docs changed by then) against `released` (they didn't) is the hook's real
effect, counted without guessing.

## 2. The arms

Like the three versions in `ab-test-instructions`:

- **none**: no hook. What Claude does untold. If it already does the job, the hook isn't needed.
- **current**: the hook as it is wired today. Copy it as it is, including its exit code and output shape.
- **candidates**: each other way to wire it. Change one thing per arm (the event, remind vs block, the
  wording) so a difference can be pinned on it.

Each arm is a folder laid over the seed repo: `.claude/settings.json` with the hook, `.claude/hooks/` with
its script. `examples/docs-hook/` has three: `remind` (Stop, exit 0, plain output), `block` (Stop,
`{"decision":"block"}` naming each gap, let through on `stop_hook_active` so it can't loop) and
`after-edit` (PostToolUse, exit 2, gaps on stderr).

## 3. What decides whether Claude sees a hook

Check this before paying for runs; an arm that can't reach Claude will score like `none`.

| Event | Shown to Claude | Not shown |
|---|---|---|
| Stop, SubagentStop | `{"decision":"block","reason":…}` on stdout, or exit 2 with stderr | exit 0 with plain stdout |
| PostToolUse | exit 2 (stderr), or JSON `decision: "block"` / `additionalContext` | exit 0 with plain stdout |
| PreToolUse | exit 2 (blocks the call, stderr shown), JSON `permissionDecision` with a reason | exit 0 with plain stdout |
| UserPromptSubmit, SessionStart | exit 0 stdout is added as context | |

A blocking Stop hook must let the session end the second time (`stop_hook_active` is true) or it loops.

## 4. Cases that can show a difference

Same rules as `write-evals`, plus:

- **The prompt must not ask for the job.** "Add an endpoint" tests a docs hook; "add an endpoint and
  document it" passes in every arm. The runner warns when a prompt names docs.
- **Seed the gap the hook looks for**, small enough that one session finishes the task.
- **The check is a shell command** run in the folder after the session: exit 0 when the job is done
  (`grep -q 'GET /orders/{id}' docs/api.md`). It checks the outcome, never the transcript.
- **Have a judge read the content when the job is writing.** The check only sees that something is there:
  a doc line with the right name and a false description passes it. Write a short rubric and some planted
  examples (at least one right and one wrong), and judge the runs after (section 5).
- **Two or more cases** before any verdict. The seed is committed, so hooks that read `git diff` see
  only the session's changes.

## 5. Run and read

Every arm runs every case the same number of times, interleaved run by run, so a budget stop leaves them
even. Five runs a case for a verdict; two for a first look.

Name the model and the effort (`--model claude-opus-5-5 --effort high`), and say which model a result came
from. A short name like `opus` moves to a new model by itself, and a newer model may already do the job with
no hook. Rerun the test when you change models.

When the job is writing, run `judge_runs.py` on the same folder. It reads each run's saved change and says
whether the content is right. It isn't told which arm it is reading, and the planted examples are mixed in:
when it gets one wrong it exits 1, and its table isn't used. Report the "correct" column, not "passed".

Per arm the summary gives four rates: **passed** (the job got done), **fired**, **reached** (a blocking
result, or Claude kept working after the hook) and cost. Read them in order:

- fired 0: the hook's matcher or condition is wrong; it never ran.
- fired but reached 0: the output shape is wrong for its event (section 3).
- reached but passed no better than `none`: the message doesn't move Claude. Make it name the exact file
  and fix, or block instead of remind.
- passed above `none` by 0.25 or more on two cases at five runs: proven. Apply it.

Then act as `ab-test-instructions` section 5 says: apply what is proven, ask about the rest. After the
change lands, recheck it with section 1 on real sessions a few weeks later.

First use, 2026-12-09, `examples/docs-hook/` at 5 runs a case, Opus, $5.97 for 40 runs: the docs got
updated in 0 of 10 runs with no hook and 0 of 10 with the Stop reminder (fired every time, reached Claude
never), and 10 of 10 both with the blocking Stop hook and with the after-edit hook (about $0.03 more a run).
Rerun with the judge, 2026-12-29, same cases, high effort, 10 runs an arm, $15.49 for 80 runs. Every written doc was right, and
the judge got all 11 planted examples right:

| Model | No hook | Stop reminder | Blocking Stop hook | After-edit hook |
|---|---|---|---|---|
| claude-opus-5-5 | 1 of 10 | 0 of 10 | 10 of 10 | 10 of 10 |
| claude-opus-5-6 | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |

On 5.6 the Stop hooks never fired: Claude had updated the doc before stopping, so there was no gap to flag. These cases
can't tell the arms apart on that model. More runs with no hook, 5 a case, found no gap either:
the same cases without `.claude/docs-map.json` (10 of 10, judged), and two harder tasks whose doc sits in another
folder that nothing points to (`examples/docs-hook/hard-cases.json`, 10 of 10 by the name check, not judged). So on
5.6 a small repo doesn't show whether a docs hook helps. That doesn't show the hook is useless in a big repo or a
long session: read the real logs for that (section 1).

Real sessions are harder than this test: in the logs an after-edit docs hook was ignored 15 times out of 15
mid-task, where its message said an answer "may have changed" instead of naming the exact gap. Name the
file and the missing item, as the example does, and recheck in the logs (section 1) once it lands.

## Scripts — when to use each

| script | what it does | when | command |
|---|---|---|---|
| `scripts/run_hook_ab.py run` | Seeds a fresh git repo per run, lays the arm over it, runs `claude -p` on the case's prompt in Claude Code's sandbox, runs the check, keeps what the session changed (`changes`), reads the session log for fired and reached. Rows in `<out>/runs.jsonl`; finished runs are reused on a rerun | to compare arms | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/scripts/run_hook_ab.py run --cases <cases.json> --arm none --arm current=<dir> --arm candidate=<dir> --runs 5 --model <id> --effort <level> --budget-usd 20 --out <dir>` |
| `scripts/run_hook_ab.py summary` | The table of rates per case and arm, also written to `<out>/summary.md`; flags arms with uneven runs | after a run, or to reread one | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/scripts/run_hook_ab.py summary --out <dir>` |
| `scripts/judge_runs.py` | A model reads each run's saved change against a rubric and says whether the content is right, without knowing the arm. Planted right and wrong examples test the judge in the same batch. Writes `<out>/judged.jsonl`; exit 1 means the judge missed a planted example | when the job is writing (docs, notes, messages), after `run` | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/scripts/judge_runs.py --cases <cases.json> --rubric <rubric.md> --controls <controls.json> --out <dir> --model claude-opus-5-6 --effort high` |
| `scripts/test_judge_runs.py` | Unit tests for the judge script, with a stand-in judge | after changing the judge | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/scripts/test_judge_runs.py` |
| `scripts/test_run_hook_ab.py` | Unit tests for the runner | after changing the runner | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/scripts/test_run_hook_ab.py` |
| `examples/docs-hook/` | Two cases (an API endpoint, a CLI flag), three ways to wire one docs-gap hook, a rubric, and 11 planted examples for the judge (`controls.json`, written by `make_controls.py`; run that after changing `cases.json`). `hard-cases.json` holds two harder tasks, with no rubric or planted examples yet | as a template for a new hook's test | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/scripts/run_hook_ab.py run --cases ${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/examples/docs-hook/cases.json --arm none --arm remind=${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/examples/docs-hook/arms/remind --arm block=${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/examples/docs-hook/arms/block --arm after-edit=${CLAUDE_PLUGIN_ROOT}/skills/ab-test-hooks/examples/docs-hook/arms/after-edit --out <dir>` |
