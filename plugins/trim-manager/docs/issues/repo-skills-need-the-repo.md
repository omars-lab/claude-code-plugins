# A skill that works on one repo has to be tested inside that repo

```mermaid
flowchart LR
  E[empty temp folder] -->|"case: 'record that decision'"| N[Claude looks for the decisions file,<br/>finds nothing, stops] --> F[skill never fires: 0 of 6]
  R[throwaway checkout of the repo,<br/>skill version swapped in, hooks off] --> Y[the files the request names exist]
```

`hifth` is one of the author's repos; `decide` is its skill for putting an open question to a person and recording the answer.

- **Tried:** each run in a fresh, empty git folder, with the skill copied into `.claude/skills/`.
- **Seen (2026-12-06, hifth's `decide`, 10 runs, $2.53):** the 4 "should not fire" cases passed.
  The skill fired in none of the 6 "should fire" cases. A probe showed the skill loads fine (a toy
  skill in the same setup fired). The cases name the repo's own files, so Claude went looking,
  found nothing and stopped.
- **Changed:** `run_eval.py --fixture-repo <repo>` (also on `weigh.py`). Each run gets a detached
  `git worktree` of the repo at its current commit, with the version under test copied over the
  skill. Hooks are off (`--settings '{"disableAllHooks": true}'`) so the repo's own hooks can't
  act on the copy. The checkout is removed after the run.
- **Then:** four checkouts added at once collided (git exit 128), and the crash lost every result.
  Adding and removing checkouts now takes a lock, and a case that can't start is scored as errored
  without stopping the others.
- **Cost:** each run now also reads the repo's own CLAUDE.md, so runs cost more. Measured
  $0.13–$1.36 per run on Opus.
