---
name: prepare-loop
description: Sets up a /loop that a freshly cleared session can run alone, after tidying the repo first. Moves each completed task to the done log with its evidence and deletes it from the task list, consolidates worktrees (removes only the ones proven contained, keeps the branches, lists the rest with a choice), batches the work into one branch and one PR per repo, writes a self-contained loop prompt at .claude/loop/<name>.md (where things are, pages to keep true, every open task in full with a done-when, a progress score, the run steps, the rules, a log), and runs a readiness check before saying "ready to clear". Use when someone says "prepare a loop", "set this up so I can clear the session", "hand this off to a loop", "write the loop prompt", "tidy up before I clear", or "is the loop ready". Not for running one issue to a pull request (that is development-loop).
---

# Prepare a loop

A cleared session knows nothing: not the task list, not the worktrees, not which page a change
breaks. This skill makes the repo tidy and writes one prompt file that carries everything, so
`/loop <that file>` in a new session picks up where this one stopped.

## Scripts

`<skill>` is this skill's folder. Plain `python3`, no installs. Each has a `--selftest`.

| Script | What it does | When | Command |
|---|---|---|---|
| `scripts/audit_worktrees.py` | One row per worktree: branch, dirty, unpushed, PR state, containment proof, removable. Read-only | Step 2 | `python3 <skill>/scripts/audit_worktrees.py --repo . --kept origin/main [--kept <batch branch>]` |
| `scripts/check_ready.py` | Checks the prompt: every section, a done-when on every item, every open task named, the pages table, the start line, committed and pushed | Step 5, before "ready to clear" | `python3 <skill>/scripts/check_ready.py --prompt .claude/loop/<name>.md --tasks <scratch file>` |
| `templates/loop-prompt.md` | The prompt's shape, with `FILL IN` marks | Step 4 | copy to `.claude/loop/<name>.md` |

## Task Management (MANDATORY)

```javascript
TaskCreate({ subject: "Move done tasks to the done log", description: "Each completed task: a done-log bullet with its evidence, newest first, then TaskUpdate deleted", activeForm: "Moving done tasks" })
TaskCreate({ subject: "Consolidate worktrees", description: "Audit every worktree; remove only proven, clean, unoccupied ones; list the rest with a choice", activeForm: "Consolidating worktrees" })
TaskCreate({ subject: "Batch the PRs", description: "One branch and one PR per repo, one version bump, one full gate, one push; name each check that couldn't run", activeForm: "Batching the PRs" })
TaskCreate({ subject: "Write the loop prompt", description: ".claude/loop/<name>.md from the template, every open task in full", activeForm: "Writing the loop prompt" })
TaskCreate({ subject: "Run the readiness check", description: "check_ready.py prints 0 problems, then say ready to clear", activeForm: "Checking readiness" })
TaskUpdate({ taskId: "2", addBlockedBy: ["1"] })
TaskUpdate({ taskId: "3", addBlockedBy: ["2"] })
TaskUpdate({ taskId: "4", addBlockedBy: ["3"] })
TaskUpdate({ taskId: "5", addBlockedBy: ["4"] })
```

- Mark each task `in_progress` when it starts and `completed` the moment it is done. A step that
  only partly finished is not done.
- `TaskCreate` new work as it turns up (a worktree that needs a choice, a check that couldn't run),
  naming who it waits on.
- These five are this skill's own tasks: they close before the readiness check, so they never
  land in the prompt. Every other open task does.

## The steps

### 0. Look before touching anything

1. `claude-sessions <repo dir>` for each repo involved. Write down who else is there and which
   paths they work on. Never edit, commit in or remove a worktree another session is in.
2. `git status` in each repo. Uncommitted work is not yours to sweep into a commit: ask about it.

### 1. Move done tasks

1. `TaskList`. For each completed task, find its evidence: the commit, the PR, the record line,
   the command and what it printed. A task with no evidence is not done: reopen it and say why.
2. Find the done log: the repo's task config (`DONE_FILE` in `.claude/hooks/task-management.conf`)
   or `docs/tasks/done.md`. None: ask where, with `AskUserQuestion`.
3. Add one bullet per task at the top (newest first), with the task's own words and the evidence.
   The words matter: a task-deletion guard may look for the task's text in the done log.
4. Then `TaskUpdate` each one to `deleted`. Write the bullet first, delete second.

### 2. Consolidate worktrees

1. Run `audit_worktrees.py`. Pass every ref the work could already be in with `--kept`: the base,
   and the batch branch once it exists.
2. A row is removable only when all hold: `PROVEN`, `clean`, not the main worktree, and no session
   in it (step 0). The proofs the script accepts:
   - **ancestor**: the tip is an ancestor of a kept ref;
   - **squash**: a commit on the kept ref has the tip's tree (`git diff --stat <tip> <squash>` empty);
   - **cherry**: `git cherry <kept> <branch> <merge base>` prints only `-` lines.
3. Remove each removable one with `git worktree remove <path>`. Keep the branch.
4. For every other row, one `AskUserQuestion` with three options: fold it into this repo's batch
   PR, give it its own PR, or drop it. Show its diff against the base before "drop" is chosen.
   Write the answer and the reason into the prompt (step 4).
5. `PR state: unknown (gh: ...)` means the forge isn't one `gh` reaches. Say so; don't read it as
   "no PR".

### 3. Batch the PRs

1. One branch and one PR per repo. Commits from this session and its sub-agents land on that
   branch.
2. One version bump (plugin, package, CLI), one full gate on the final tree, one push. Pushing and
   opening the PR are shared state: ask first.
3. In the PR body, name each check and what it printed, and each check that couldn't run and why.
4. A worktree folded into the batch: re-run `audit_worktrees.py --kept <batch branch>` after the
   fold, and remove it only once it is proven.

### 4. Write the loop prompt

1. Copy `templates/loop-prompt.md` to `.claude/loop/<name>.md` in the repo the loop works in (the
   batch worktree when there is one). Fill in every `FILL IN`.
2. **Where things are:** repos, worktrees and their PR, other sessions there, plans with their open
   step ids, the done log, memory and gotchas, instances and how writes are made there, fixtures
   and their undo lines.
3. **Pages to keep true:** every published page the open work could make wrong. One row each: page,
   URL, source file, the newest comment id and time (`ArtifactComments read`), and how to republish.
   No pages: write "none".
4. **Goal and done-when:** every open task from `TaskList`, written out in full (what, why, the
   ids, who waits on whom), in critical-path order, each with a "Done when" another session could
   check. Re-check each stale task against today's state and mark what you found.
5. **Progress:** a count the next session can recompute from evidence.
6. **Each run, Rules, How to start, Log:** keep the template's lines; add the repo's own (which
   writes need the owner's OK, person-only steps, secrets).
7. Don't put a commit's own sha in the file it commits: an amend changes it. Name it by its
   subject, or log it in the next commit.

### 5. Readiness check

1. Write the open task keys (one short phrase or id per line, from `TaskList`) to a scratch file
   outside the repo.
2. `check_ready.py --prompt .claude/loop/<name>.md --tasks <that file>`. It must print 0 problems.
3. Then confirm by eye what the script can't see: every page that must stay true is in the table,
   stale items are marked, and no sha points at its own commit.
4. Only then say "ready to clear", with the exact start line. When the file lives in a worktree,
   the next session may open in the main checkout, so give the absolute path:
   `/loop /abs/path/to/repo-worktree/.claude/loop/<name>.md`.

## User Interaction

- One `AskUserQuestion` per decision: uncommitted work found, a worktree's fate, where the done
  log lives, a push or PR, a stale task that may be dropped.
- Never remove a worktree, push or open a PR without the evidence above, and the person's OK for
  shared state.

## Examples

### Example 1: a repo with three worktrees
`audit_worktrees.py` prints: `repo-docs` PROVEN squash, clean; `repo-spike` UNPROVEN, 4 unpushed;
`repo-fix` PROVEN ancestor but another session is in it. Remove `repo-docs`; ask about `repo-spike`
(fold, own PR, or drop after its diff); leave `repo-fix` and name the session in the prompt.

### Example 2: the prompt lives in a worktree
The batch is on `~/work/sample-repo-batch`, PR 12. The prompt goes in that worktree, and the
start line reads `/loop /Users/me/work/sample-repo-batch/.claude/loop/open-work.md`, because the next
session opens in `~/work/sample-repo`, which has no such file.

## Success Criteria

- [ ] No completed task is left in `TaskList`; each has a done-log bullet with evidence.
- [ ] Every removed worktree had a named proof; every kept one has a recorded choice.
- [ ] One branch and one PR per repo; the checks and the ones that couldn't run are named.
- [ ] `check_ready.py` prints 0 problems, and the start line has the right path.

## Common Mistakes to Avoid

1. **Removing a worktree on a hunch.** "It was merged" is not a proof. Name the ancestor, squash or
   cherry result.
2. **Summarizing open tasks.** "See the task list" is empty in the next session. Write each out.
3. **A relative start line from a worktree.** The next session can't find the file.
4. **A missing PR read as "none".** `gh` can't see every forge.

## Key Learnings

- 2030-01-15, sample-repo: a worktree looked merged but its squash carried one fewer file. The tree
  check (`git diff --stat`) caught it; the branch got its own PR 41. Rule: prove, don't eyeball.
- 2030-01-15, sample-repo: the loop prompt said "open tasks: see TaskList" and the next session
  started with nothing. Rule: every open task in full, checked by `check_ready.py --tasks`.
- 2030-01-22, demo-service: the prompt lived in a worktree and the start line was relative; the new
  session opened in the main checkout. Rule: absolute path when in a worktree.
- 2030-01-22, demo-service: a log line named the sha of the commit that added it; an amend changed
  it. Rule: never put a commit's own sha in its file.
