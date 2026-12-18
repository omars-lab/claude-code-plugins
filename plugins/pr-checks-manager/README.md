# pr-checks-manager

Checks that run on your own machine, counted by GitHub like CI's required checks.

A local check (tests that need a local service, a Claude code review, anything CI can't run) posts
its result to the pull request's commit as a commit status named `local/<name>`. Branch protection
requires those names, so GitHub won't merge until they pass on the latest commit.

| Skill | What it does |
|---|---|
| `setup-pr-checks` | Lists the local checks in `.github/required-checks`, runs a check and posts its status, adds the names to the branch's required checks (dry run first), and shows their state on HEAD |

Needs git, Node 18 or later and the GitHub CLI (`gh`), signed in. No installs.
