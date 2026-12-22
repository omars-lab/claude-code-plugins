# trim-manager

Proves which sentences of a skill or a CLAUDE.md change what Claude does, using tests built from
past sessions. Start with `/trim-manager:introduce`. The research behind it is
in [docs/research/consolidated.md](docs/research/consolidated.md).

Install, in Claude Code:

```
/plugin marketplace add omars-lab/claude-code-plugins
/plugin install trim-manager@omars-lab
```

Needs Python 3.9 or later, git, and the `claude` command signed in. Test runs cost real tokens.
