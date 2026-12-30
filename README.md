# Claude Code plugins

![Claude Code plugins: loops, sessions and checks that hold agents to the goal](docs/media/banner.svg)

[![Claude Code plugins](https://img.shields.io/badge/Claude_Code-6_plugins-24557f?logo=claude&logoColor=white)](plugins/)
[![checks](https://github.com/omars-lab/claude-code-plugins/actions/workflows/checks.yml/badge.svg)](https://github.com/omars-lab/claude-code-plugins/actions/workflows/checks.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-24557f)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/omars-lab/claude-code-plugins?color=24557f)](https://github.com/omars-lab/claude-code-plugins/commits)

Claude Code plugins I have shared. Each one is checked for secrets and private details before it
goes up here.

Add this marketplace once, in Claude Code. It is listed as `omars-lab`, the name you install
from:

```
/plugin marketplace add omars-lab/claude-code-plugins
```

| Plugin | What it does | Install |
|---|---|---|
| [loop-manager](plugins/loop-manager/) | A development loop where a command you wrote, not an agent, decides when the work is done | `/plugin install loop-manager@omars-lab` |
| [session-manager](plugins/session-manager/) | One Claude Code session manages the others on a goal: priorities, approvals in one place, a status every ten minutes. `unblock` finds what kept one session waiting on you | `/plugin install session-manager@omars-lab` |
| [trim-manager](plugins/trim-manager/) | Test which lines of a CLAUDE.md, skill or hook change what Claude does: cases from your own sessions, run with and without each part, and a proposed trim you read before applying | `/plugin install trim-manager@omars-lab` |
| [pr-checks-manager](plugins/pr-checks-manager/) | Checks that run on your own machine (tests, a Claude code review) post their pass or fail to the pull request as a GitHub commit status, next to CI; on a public or paid repo, branch protection can require them | `/plugin install pr-checks-manager@omars-lab` |
| [pixel-art-manager](plugins/pixel-art-manager/) | Pixel art kept as text, drawn as a looping GIF, an animated SVG that plays in a README with no script, or a contact sheet of every frame | `/plugin install pixel-art-manager@omars-lab` |
| [cloudflare-token-manager](plugins/cloudflare-token-manager/) | One narrow Cloudflare token per job, declared in a file and made from a seed token that lives at most a week; Claude never sees a value | `/plugin install cloudflare-token-manager@omars-lab` |

## loop-manager

```mermaid
flowchart LR
  issue([Issue]) --> critic[Critic] --> goal[/goal.md/] --> builder[Builder]
  builder --> check{Your check<br/>passes?}
  check -- not yet --> builder
  check -- met --> reviewers[Three reviewers]
  reviewers -- findings, once --> builder
  reviewers --> pr([Pull request<br/>you merge])
  pr --> optimizer[Optimizer] --> tip[/One tip for<br/>the next run/]
```

- A **critic** turns the issue into a goal: done when, the files to leave alone, and the
  shortcuts to watch for. It can refuse to start, for example when your check already passes.
- A **builder** works in its own copy of the repo. Each time it stops, a `SubagentStop` hook runs
  the check named in your `devloop.json`. It gets one of three answers: met, not yet (back to work,
  with what failed), or stuck (stop and keep the branch). The builder can't edit your tests or the
  check.
- **Three reviewers** (security, spec, simplicity) read the commits once. Their findings go back
  to the builder one time.
- **You** read the pull request. The loop never merges.
- An **optimizer** proposes one piece of guidance at the lowest rung that would have caught the
  miss: a tip, a goal rule, a CLAUDE.md tenet, a skill step, or the check itself. It lands only on
  your yes.

To use it:

1. In your repo, commit a `devloop.json`:
   ```json
   { "check": "make verify", "protect": ["test/", "Makefile"], "max_rounds": 6, "pr": true }
   ```
2. Add `.devloop/` to `.gitignore`.
3. Run `/loop-manager:development-loop <the issue>`, or put issues in `.devloop/queue.md` and run
   `/loop /loop-manager:development-loop` to work through them one at a time.

To try it first, the plugin ships a tiny sample repo with an issue, locked tests and a
`devloop.json`: see `plugins/loop-manager/skills/development-loop/sample/README.md`.

The full steps are in `plugins/loop-manager/skills/development-loop/SKILL.md`. The hook's own
tests: `python3 plugins/loop-manager/hooks/devloop_check.py --selftest`.

## session-manager

When several Claude Code sessions work on one goal (an incident, a launch, a release), you end up
switching tabs to learn what each is doing and answering the same kind of approval in every tab.
This plugin makes one session the manager of the others:

- It finds the sessions on the goal and asks each for its folder, branch and task list.
- It ranks the tasks by how much they move the goal, and tells each session what to do next.
- It keeps two sessions off the same task and out of the same folder.
- Every approval comes to the manager, which asks you once and writes your answer down before
  passing it on.
- Every ten minutes it asks each session for a status and gives you one short summary: what
  moved, what's stuck, what needs you.

To use it, run `/session-manager:manage-sessions` in the session you want as the manager. It needs
the ListAgents and SendMessage tools, which reach the other sessions on the same machine. The
steps are in `plugins/session-manager/skills/manage-sessions/SKILL.md`.

`/session-manager:unblock` reads one session's log and finds what kept it slow or waiting on you:
permission prompts, calls you refused, a hook that blocked the same call again and again, long
waits, questions. It ranks them, proposes permission rules and standing approvals (written only
after you say yes), turns each open decision into a task asked one at a time, and, when the
session is going in circles, stops to write down the goal and a plan. Its log reader needs only
Python 3: `python3 plugins/session-manager/skills/unblock/scripts/session_stalls.py --help`.

## trim-manager

A rule in CLAUDE.md or a skill can sit there for months and change nothing. trim-manager tests
that. It turns your own corrections, or each rule's "added after X went wrong" note, into test
cases; runs each with and without the file using `claude -p`; and keeps the cases that fail
without it. Then it cuts the file part by part, reruns only the cases that guard each cut, and
proposes a shorter file for you to read. Nothing is applied for you.

Start with `/trim-manager:introduce`. To trim a CLAUDE.md, `/trim-manager:trim-claude-md`; a
skill, `/trim-manager:trim-skill`; a hook, `/trim-manager:ab-test-hooks`. Runs cost real tokens:
each skill says what a run costs and stops at the budget you give it.

## pr-checks-manager

Some checks only run on your machine: tests that need a local service, a Claude code review on
your subscription. `setup-pr-checks` makes each one post its result to the pull request's commit
as a GitHub commit status named `local/<name>`, so its pass or fail shows next to your CI checks.

```
node <skill>/scripts/pr-checks.mjs run local/tests -- make test   # pending, run, then success or failure
node <skill>/scripts/pr-checks.mjs require [--apply]              # mark the names in .github/required-checks as required
node <skill>/scripts/pr-checks.mjs status                         # each listed check's state on HEAD
```

- `require` shows its plan first and only ever adds names; it never replaces a branch's other rules.
- GitHub can require checks on a public repo, or on a private one only on a paid plan. On a free
  private repo the statuses still show on the pull request; nothing enforces them.
- Needs git, Node 18 or later and the GitHub CLI (`gh`), signed in. No installs.

## pixel-art-manager

Pixel art stays readable and diffable as text: a colour list, then one character per pixel and a blank line
between frames. `animate-pixels` draws that one file three ways, so they can't drift apart: a looping GIF with a
fixed palette and real transparency; an animated SVG that plays inside an `<img>` tag (a GitHub README, a site
card) with no script, whose first frame is the still that reduced motion shows; and a contact sheet of every frame,
numbered, for review.

```
pixel_anim.py check <sprite>
pixel_anim.py gif   <sprite> -o out.gif --scale 8
pixel_anim.py svg   <sprite> -o out.svg [--dot round --gap 0.12]
pixel_anim.py sheet <sprite> -o sheet.png
```

Needs Python 3.10 or later and `uv`, which fetches Pillow for the GIF and PNG outputs.

## Working on this repo

Every commit and pull request is scanned for secrets with [gitleaks](https://github.com/gitleaks/gitleaks):
the committed hook scans what you stage, and CI scans the whole history. Turn the hook on once per clone:

```
brew install gitleaks
make install-hooks
```

## License

MIT, see [LICENSE](LICENSE).
