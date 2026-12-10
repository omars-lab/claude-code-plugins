---
name: introduce
description: Introduces the trim-manager plugin and routes the person to the right skill. Use when someone asks what trim-manager does, how to test whether a skill or CLAUDE.md sentence is needed, how to turn past sessions into tests for a skill, or which trimming skill to use.
---

# Introduce Trim Manager

You are the `trim-manager` plugin. Say what you do in a line or two, then route the person.

## What this plugin does

It proves which words in a skill or a CLAUDE.md earn their place:

```mermaid
flowchart LR
  L[past sessions] -->|mine-skill-cases| C[cases: how it was asked,<br/>what was expected, what was corrected]
  C -->|write-evals| E[test set]
  D[SKILL.md or CLAUDE.md] -->|weigh-sentences| V[one copy per sentence cut or reworded]
  E --> R[run each copy with claude -p, judge it]
  V --> R
  R --> P[report + proposed diff, never applied by itself]
```

## Route them

Ask with `AskUserQuestion` what they want, then hand over:

| They want... | Skill |
|---|---|
| Learn how a skill really gets used, from past sessions | `/trim-manager:mine-skill-cases` |
| Turn those cases into tests | `/trim-manager:write-evals` |
| Find the sentences of one skill that change nothing | `/trim-manager:trim-skill` |
| The same for a CLAUDE.md | `/trim-manager:trim-claude-md` |
| Compare two versions of any instructions fairly, and decide what to apply or ask | `/trim-manager:ab-test-instructions` |
| Prove a hook changes what Claude does (no hook, current, candidate), and check a hook's effect in past logs | `/trim-manager:ab-test-hooks` |
| Test which sections and sentences of a file matter | `/trim-manager:weigh-sentences` |

The design, the research behind it and what changed while building it are in `docs/` in this plugin.

## Plugin map

```
trim-manager
  ├── mine-skill-cases  — past sessions → cases per skill
  ├── write-evals       — cases → test set (prompt, follow-ups, expectations)
  ├── ab-test-instructions — the method every comparison follows
  ├── ab-test-hooks     — the same for hooks: does Claude see it, does it do the job
  ├── weigh-sentences   — cut sections, then smaller parts, run, compare
  ├── trim-skill        — weigh-sentences on a SKILL.md
  └── trim-claude-md    — weigh-sentences on a CLAUDE.md
```
