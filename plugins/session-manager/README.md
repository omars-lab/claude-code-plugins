# Session Manager

Make one Claude Code session the manager of the other sessions working on the same goal, and
find out what keeps a session slow or waiting on you.

## Getting Started

```bash
# Add the marketplace once, then install
/plugin marketplace add omars-lab/claude-code-plugins
/plugin install session-manager@omars-lab

# Learn what this plugin can do
/session-manager:introduce
```

## Skills (3)

| Category | Skill | What it does |
|---|---|---|
| **Intro** | `introduce` | Explain plugin capabilities |
| **Manage** | `manage-sessions` | Find the sessions on a goal, set their priorities, route approvals, check in on a timer |
| **Unblock** | `unblock` | Read a session's log, rank what stalled it, propose permission rules, standing approvals and one task per decision, and get a circling session back to a written goal |

`manage-sessions` is a single `SKILL.md` with no scripts, so it also works copied on its own into
`~/.claude/skills/manage-sessions/SKILL.md`. `unblock` has one Python 3 script (standard library
only) in its own `scripts/` folder.

## Requirements

- Claude Code with ListAgents and SendMessage (cross-session messaging), for `manage-sessions`
- Python 3, for `unblock`

---

**Part of**: [omars-lab Claude Code plugins](../../README.md)
