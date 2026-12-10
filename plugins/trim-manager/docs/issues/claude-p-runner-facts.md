# What `claude -p` does when we use it as a test runner

Checked 2026-12-06 with Claude Code on Opus 5.5, from a throwaway folder that held a one-line
CLAUDE.md ("the codeword is PELICAN") and a toy plugin with one skill. Each answer below decides
part of `run_eval.py`.

```mermaid
flowchart LR
  T[fresh temp folder] -->|git init| G[folder is a repo]
  G -->|CLAUDE.md variant| R["claude -p --setting-sources project<br/>--plugin-dir variant --output-format stream-json"]
  R -->|session id| F["claude -p --resume id 'correction'"]
  F --> X[delete ~/.claude/projects/&lt;temp folder&gt;]
```

| question | answer | what the runner does |
|---|---|---|
| Does a run read the working folder's CLAUDE.md? | **Only if the folder is a git repo.** Without `git init`, the run said no CLAUDE.md was loaded. | `git init` every temp folder before writing the CLAUDE.md variant. |
| Does `--setting-sources project` keep the user's `~/.claude/CLAUDE.md` out? | **Yes.** Without the flag, the run quoted the global "Speak plainly" heading. With it, the answer was NONE. | Always pass `--setting-sources project`. A test that wants the global file supplies it as the variant. |
| Does `--plugin-dir` load a skill copy? | **Yes.** The toy skill fired and its fixed reply came back. Still unchecked: whether an *installed* plugin with the same skill name also loads. `--setting-sources project` should keep installed plugins out, but check it on the first real skill. | Point `--plugin-dir` at the original or the trimmed copy. |
| Can a correction be a real second turn? | **Yes, with `--resume <session-id>`.** The help text says sessions saved with `--no-session-persistence` can't be resumed. | Keep the session, then delete its log folder after the case. |
| Where do skill calls and the cost show? | `--output-format stream-json --verbose`: `assistant` lines carry `tool_use` blocks (a Skill call is `name: "Skill"`). The last line is `type: "result"` with `result`, `total_cost_usd` and `session_id`. | Look for fired skills in the `tool_use` blocks. Add up the cost from the `result` lines. |
| What does one run cost? | $0.08–0.10 on a tiny prompt with no CLAUDE.md. The same prompt with the 492-line global CLAUDE.md loaded cost $0.32. | Plan for about $0.10–0.40 per run. A 10-case × 3-run suite is about $3–12 per variant. |

## The catch: test runs land in the session logs we mine

Each test run saves its log under `~/.claude/projects/<encoded temp folder>/`. Left alone, the
next mining pass would read our own test runs as real sessions. So:
- the runner deletes that folder when the case ends;
- the miner skips any project folder whose name contains the runner's temp prefix.
