---
name: mine-skill-cases
description: Read one project's past Claude Code sessions and list every time a skill was used, with the message that led to it and what the person said or did right after (a follow-up, an interrupt, a refused tool call with its reason). Use when asked "how do I actually use this skill", "what do I usually correct after skill X", "mine my sessions for skill test cases", "retro on my skills", or as the first step before trimming a skill.
---

# Mine skill cases

Turns session history into the raw material for a skill's tests: how it gets asked for, and
what got corrected after it ran.

```mermaid
flowchart LR
  L["~/.claude/projects/&lt;dir&gt;/*.jsonl"] -->|mine_cases.py read| U[uses.jsonl:<br/>trigger, skill, next 3 actions, signals]
  U -->|mine_cases.py stats| S[uses per skill,<br/>how many show a correction]
  U -->|write-evals| C[test cases]
```

## Steps

1. Find the project folder: `ls ~/.claude/projects | grep <repo>`.
2. Run `read` in the background (a big project has gigabytes of logs) into the scratchpad. The output
   holds raw transcript text, so it **never** goes into a commit.
3. Run `stats` and show the table: which skills get used most, and how many uses were followed by
   a likely correction.
4. Hand the skill to trim to `/trim-manager:write-evals`.

## What counts

- **A use** is the hidden note Claude Code adds when a skill loads ("Base directory for this skill:"),
  whether Claude called it or the person typed `/skill`. Built-in commands (`/model`) never count.
- **Signals** come from simple rules, not judgement: `interrupt`, `refused`, `refused_with_reason`
  (the person typed why), `starts_like_correction` ("no", "why", "instead", "don't"…). The
  case-writer agent decides what was really a correction.
- Folders made by the test runner (`trim-manager-run…`) are refused. They hold our own test runs.

## Scripts — when to use each

| script | what it does | when | command |
|---|---|---|---|
| `scripts/mine_cases.py read` | streams one or more projects' logs into `uses.jsonl`, each use tagged with its `project` | first, and again after new sessions (`--since`) | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/mine-skill-cases/scripts/mine_cases.py read --project-dir ~/.claude/projects/<dir> [--project-dir <another>] --out <scratch>/uses.jsonl [--skill NAME] [--since YYYY-MM-DD] [--after 3]` |
| `scripts/mine_cases.py stats` | uses per skill, how many with a signal | after `read` | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/mine-skill-cases/scripts/mine_cases.py stats --uses <scratch>/uses.jsonl` |
| `scripts/mine_cases.py selftest` | its tests on invented logs | after changing it | `python3 ${CLAUDE_PLUGIN_ROOT}/skills/mine-skill-cases/scripts/mine_cases.py selftest` |

The log format is not published. A file whose rows lack the `origin` field logs
`ev=format_unknown` and is skipped and counted. If no file can be read, the script stops with exit 3,
and the fix goes in `classify()`.
