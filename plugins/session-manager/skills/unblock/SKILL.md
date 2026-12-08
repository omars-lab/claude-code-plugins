---
name: unblock
description: Reads one Claude Code session's log and finds what kept it slow or waiting on the person - permission prompts, refused calls, hooks that blocked the same call again and again, long waits, questions - ranks them, then proposes lasting fixes. Permission rules written as patterns, standing approvals saved to memory once the person says yes, one task per decision they still have to make (asked one at a time), and, when the session is going in circles, a written goal and plan with tasks worked backwards from it. Use when someone says "unblock", "/unblock", "why does this session keep asking me", "too many permission prompts", "this session keeps asking me questions", "this session is going in circles", "it's running around like a headless chicken", or "what slowed this session down". Not for running several sessions at once (manage-sessions), or for a general allowlist from all transcripts (the built-in fewer-permission-prompts).
---

# Unblock a session

A session that keeps stopping to ask costs the person more than one that is merely slow. This skill
reads the session's log, finds what stopped it, and turns each repeat into something that lasts:
a permission rule, a standing approval in memory, a decision asked once and written down, or a
plan the session can work from instead of guessing.

```mermaid
flowchart LR
  L[session log] --> S[session_stalls.py<br/>ranked counts]
  S --> R[1. rank the stalls]
  R --> P[2. permission rules<br/>ask, then write]
  R --> A[3. standing approvals<br/>ask, then save to memory]
  R --> D[4. one task per decision<br/>ask one at a time]
  S --> C{going in circles?}
  C -- yes --> G[5. ask the goal, write the plan,<br/>tasks worked backwards]
```

## Scripts: when to use each

`<skill>` is this skill's folder. Python 3 standard library only; it reads the log and writes
nothing.

| Script | What it does | When to use | Command |
|---|---|---|---|
| `scripts/session_stalls.py` | Reads one session log and prints ranked stalls (long waits, questions, refused, hook-blocked and path-denied calls, tool errors), the permission-mode changes in order, and going-in-circles counts. Never prints message text, tool output or error text | Step 0, every run | `python3 <skill>/scripts/session_stalls.py` (newest log for this folder), `--session <path.jsonl>` for another, `--json` for machine output, `--wait-min 2` to change what counts as a long wait |
| `scripts/test_session_stalls.py` | Tests the script on a made-up log (`scripts/fixtures/example-session.jsonl`), including that planted private text never reaches the output | After changing the script | `cd <skill>/scripts && python3 -m unittest -q test_session_stalls` |

## What the log can and can't tell you

Session logs live at `~/.claude/projects/<project>/<session>.jsonl`, one JSON entry per line. The
script uses only these signals:

| Signal | Where in the log | What it means |
|---|---|---|
| Long wait | gap between a `tool_use` entry's `timestamp` and its `tool_result`'s | A permission prompt **or** a slow command; the log can't tell them apart. Calls with `run_in_background`, a long `timeout`, or a tool that runs long by nature (Agent, WebFetch) are marked "likely a slow command" |
| Asked the person | `tool_use` named `AskUserQuestion` or `ExitPlanMode` | A question; its wait includes the time the person was away |
| Refused by the person | error result "The user doesn't want to proceed with this tool use" | They said no at a permission prompt |
| Hook block | error result starting `<Event>:<Tool> hook error` (for example `PreToolUse:Bash hook error`) | A hook stopped the call. The same block many times is the best fix target |
| Path denied | error result starting "Error: Access denied: path ..." | A tool's own allowed-folders rule |
| Tool error | error result starting `<tool_use_error>` | The tool refused the call itself (for example, editing a file not read first). The model's own slip, not the person's |
| Command failed | error result "Exit code N" | Ordinary work; counted, not ranked |
| Permission mode | `permission-mode` entries (`default`, `auto`, `plan`, ...) | Shown as the changes in order; these entries carry no time |

The ranking score is rough: minutes waited, plus one for each refused or blocked call (a retry or
a turn spent working around it). Treat it as an order to look in, not a measurement.

## Steps

### 0. Run the script

Run it on the session the person means. With no `--session`, it reads the newest log for this
folder, which is usually the session running `/unblock`. When several sessions share the folder
the newest may be another one: check the file name it prints against the session you mean (the
log's name is the session's id), and pass `--session <path>` when it differs. To find another
session, list the folder's logs by date and take the one the person names. Read the text output;
use `--json` when you want to sort or filter.

A Bash call is labelled by its first word, plus the second when it is a subcommand (`git push`,
`make test`). Commands whose second word is an argument (`cat`, `ls`, `grep` and the like) keep
one word, so a label never carries a file name.

```javascript
TaskCreate({ subject: "Read the session's stalls", description: "Run session_stalls.py on the session the person means; note the top stalls", activeForm: "Reading the session's stalls" })
```

### 1. Rank the stalls

Write a short ranked list for the person, top five at most. For each: what stopped the session,
how often, how long, and which of the fixes below it needs. Example, made up:

> 1. `Bash(npm run build)` waited 3 times, 9 min in all: likely the permission prompt, since none
>    ran in the background. Fix: a permission rule.
> 2. A hook blocked `TaskUpdate` 6 times: the session kept marking tasks done before the hook's
>    check passed. Fix: read the hook's rule, change the habit or the hook.
> 3. 4 questions before any plan existed. Fix: see step 5.

Read past the counts where they need it. A wait marked "likely a slow command" is usually not
worth a rule. A hook block that repeats may mean the hook is right and the session's habit is
wrong; say which.

### 2. Propose permission rules

For each prompt that will come up again, propose one rule, written as a pattern, never one exact
command:

| Rule | What it lets through | Where |
|---|---|---|
| `Bash(npm run build:*)` | any `npm run build`, with any flags | Project settings (`<repo>/.claude/settings.json`) |
| `Bash(git push:*)` | pushing any branch; add `Bash(git push --force:*)` to `ask` so a force-push still prompts | User settings (`~/.claude/settings.json`) |

- **User or Project:** a rule about this repo's own tools goes in Project settings; a rule about
  a tool used everywhere goes in User settings.
- **Too wide?** Put a narrower rule beside it: in `ask` to keep the prompt for the risky form, or
  in `deny` to refuse it outright. Deny wins over ask, and ask wins over allow.
- **Ask before writing any settings file**, one AskUserQuestion with the rules as options.
- If the `config-manager` plugin is installed, follow its `claude-permissions` skill for the
  write: it keeps a reason for each rule in `permissions.md` and checks it. If not, edit the file
  the person picked, or point them to `/permissions`.
- For read-only commands across all transcripts, the built-in `/fewer-permission-prompts` already
  builds an allowlist; mention it rather than doing the same here.

### 3. Propose standing approvals

Some prompts are not about a tool but about a kind of action the person keeps saying yes to:
"push the branch after the tests pass", "edit the generated docs", "run the paid API under a
dollar". For each one the log shows repeatedly:

1. Write it as one sentence: what is allowed, its limit, and what still needs asking.
2. Ask with AskUserQuestion: save it as standing, save it for this repo only, or don't save it.
3. **Only after a yes**, save it to the person's memory: use whatever memory the session already
   has (the auto-memory folder named in the session's context, or the repo's memory folder its
   `CLAUDE.md` names). Never guess a path. If the repo keeps a decisions or approvals log, add
   the line there too.

### 4. One task per decision, asked one at a time

Questions the session kept asking, or decisions it kept working around, become tasks:

```javascript
TaskCreate({ subject: "Decide: <the decision in a few words>", description: "Why it matters, what it holds up, the options", activeForm: "Asking about <decision>" })
```

Then ask each one with AskUserQuestion, **one per call**, highest value first:

- the recommended option first, marked "(Recommended)";
- each option says what happens if picked, what it buys, what it costs, and what it leads to;
- after each answer, write it where the work is tracked (the plan, the backlog, a decisions log),
  mark its task done, then ask the next.

If the `development-manager` plugin is installed, its `seek-input` skill gives the full asking
style (and builds visual choices side by side). If not, the rules above are enough.

### 5. When the session is going in circles

Signs, from the script and from reading the session:

- the same file edited many times, or edits that undo an earlier edit;
- many questions before any plan or task existed;
- several approaches started and dropped, or the same command tried again with small changes;
- the person restating the goal in different words.

The script counts the first two. The rest is your judgment from the session's own story; say
what you saw.

When it fits:

1. **Stop.** Don't start another approach.
2. **Ask what the work is for**: one AskUserQuestion about the goal, offering your best reading of
   it as the recommended option. Then ask what done looks like, if that's still unclear.
3. **Write it down**: the goal, what done looks like, the approaches tried and why each was dropped,
   and the plan. Put it in the repo's plan file: find where the repo keeps plans (its `CLAUDE.md`,
   `plansDirectory` in `.claude/settings.json`, an existing `plans/` folder); if none, use
   `.claude/plans/<slug>.md`.
4. **Work backwards**: create one task per step from done back to now, each with how you'll know
   it's done, then start the first.

If the session will be cleared and handed to a loop afterwards, the `loop-manager` plugin's
`prepare-loop` skill writes the hand-off prompt; point to it.

## Don't

- Don't quote the session's messages back in any file; the counts and your summary are enough.
- Don't write settings or memory before the person says yes.
- Don't propose a rule for one exact command; it won't match next time.
- Don't count a wait as a permission prompt when the command just ran long.
- Don't batch unrelated decisions into one question.
