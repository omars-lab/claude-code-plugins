---
name: setup-pr-checks
description: Make checks that run on your own machine (tests, a lint, a Claude code review) count as GitHub required checks. Each local check posts its result to the pull request's commit as a commit status named local/<name>, and branch protection requires those names, so GitHub will not merge until they pass on the latest commit, the same as a CI job. Use when someone says "make my local tests a required check", "set up PR checks without CI", "require the local review before merge", "post a status check from my machine", "branch protection for local checks", or "why can this PR merge without my tests". Not for writing CI workflows (GitHub Actions), and not for running a review itself.
---

# Set up PR checks that run on your machine

Some checks are cheaper, faster or only possible on your own machine: a test suite that needs a
local service, a Claude code review on your subscription, a check against files that never leave
the machine. CI can't run them, so nothing stops a pull request from merging before they ran.

GitHub already has the pieces to close that gap, and this skill only wires them up:

- **A commit status** is a result any program can post to a commit through GitHub's API, under a
  name (its "context"). CI jobs post the same kind of result.
- **Branch protection's required status checks** list names GitHub must see as passed on a pull
  request's latest commit before it allows a merge. A name posted from your machine counts exactly
  like a CI job's.

So a local check posts `local/tests` (or `local/review`) to the commit it tested, and the branch
requires `local/tests`. Push a new commit and the old result no longer counts, because a status
belongs to one commit; the check must run again.

## Rules

- **Names start with `local/`.** It keeps them apart from CI jobs in the required list and on the
  pull request, and the script refuses any other name.
- **Test exactly the commit you post to.** `run` refuses a working tree with uncommitted changes to
  tracked files, so the status never claims a commit passed when the test saw other code.
- **The list lives in the repo.** `.github/required-checks` names the local checks, one per line.
  `require` reads it and only adds: a required CI job it doesn't list is kept and reported, never
  removed. Run it without `--apply` first; it prints what it would change.
- **Private repos need a paid plan.** GitHub protects branches of a private repo only on Pro,
  Team or Enterprise; on a free plan, only public repos. `require` says so and stops. `run` and
  `status` still work there: the statuses show on the pull request, but nothing enforces them.
- **It never replaces a branch's other rules.** It turns protection on only for a branch that has
  none. A branch already protected but with no required checks is stopped with a link to the
  settings page, where "Require status checks to pass" is turned on once; after that, `require`
  adds names to the list.
- **It needs admin rights to change protection.** Without them `require --apply` fails and names
  the repo's branch settings page, where an admin can add the names by hand.
- **A check catches honest mistakes.** Anyone with write access can post a status by hand, so this
  stops a merge that forgot to run the check, not someone set on skipping it. If you need more,
  run the check in CI instead.

## Task management and when to ask

Track the setup as tasks, one per step below, so nothing is skipped:

```javascript
TaskCreate({ subject: "List the local checks", description: "Write .github/required-checks", activeForm: "Listing the local checks" })
TaskCreate({ subject: "Post each check's status", description: "Wire pr-checks.mjs run into each check", activeForm: "Wiring the checks" })
TaskCreate({ subject: "Require them on the branch", description: "require, read the plan, then require --apply", activeForm: "Requiring the checks" })
```

Ask with AskUserQuestion before `require --apply` on a repo other people push to: it changes what
everyone must pass before a merge. Give the plan's three lines (add, already required, other) in
the question. On a repo only the person uses, apply after showing the plan.

## Steps

The examples use a made-up repo, `toai-inc/toy-board`, a small kanban board for a toy maker.

1. **List the local checks** in `.github/required-checks` and commit it:
   ```
   # Checks that run on a developer's machine and post their own status.
   local/tests     # make test
   local/review    # the Claude code review
   ```
2. **Run each check on the pull request's branch** and let it post its result:
   ```
   node <skill>/scripts/pr-checks.mjs run local/tests -- make test
   ```
   It posts `pending`, runs the command, then posts `success` or `failure` with how long it took,
   and exits with the command's own exit code. Wire it into whatever already runs the check: a
   make target, a pre-push hook, or the step at the end of a review.
3. **Require them on the branch.** Dry run, read the plan, then apply:
   ```
   node <skill>/scripts/pr-checks.mjs require            # prints add / already required / other
   node <skill>/scripts/pr-checks.mjs require --apply    # needs admin rights
   ```
   `--branch <name>` for a branch other than `main`.
4. **Check before asking for a merge:**
   ```
   node <skill>/scripts/pr-checks.mjs status             # exit 0 only when every listed check passed on HEAD
   ```
   On the pull request page the names show beside the CI jobs, marked Required, and the merge
   button stays grey until each one is green on the latest commit.

## Scripts: when to use each

| Script | What it does | When to reach for it | Command |
|---|---|---|---|
| `scripts/pr-checks.mjs run` | Runs one check on HEAD and posts `local/<name>` as pending, then success or failure, to that commit | Every time the check runs, from a make target or hook | `node <skill>/scripts/pr-checks.mjs run local/tests -- make test` |
| `scripts/pr-checks.mjs require` | Reads `.github/required-checks`, compares it with the branch's required checks, and with `--apply` adds the missing ones (turning protection on if it is off) | Once per repo, and after adding a check to the list | `node <skill>/scripts/pr-checks.mjs require [--apply] [--branch main]` |
| `scripts/pr-checks.mjs status` | Shows each listed check's state on HEAD; exits 1 unless all passed | Before asking for a review or a merge | `node <skill>/scripts/pr-checks.mjs status` |
| `scripts/pr-checks.test.mjs` | Tests all three on a throwaway repo with a fake `gh`; nothing reaches GitHub | After changing the script | `node --test <skill>/scripts/pr-checks.test.mjs` |

Each command logs `ev=` lines to stderr with the UTC time (`ev=status_posted`, `ev=check_end`,
`ev=require_plan`, `ev=require_applied`, `ev=error`) and never prints a token. It needs git, Node
18 or later, and the GitHub CLI (`gh`) signed in to an account that can post statuses on the repo.
