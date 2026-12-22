# The first real trims of decide measured nothing: the full skill was always there

```mermaid
flowchart LR
  A["decide, in a hifth checkout<br/>90 runs, $72"] -->|body cut| B[every case scores the same]
  C["decide, hifth's CLAUDE.md emptied<br/>117 runs, $87"] -->|body cut| D[9 of 10 cases still pass]
  D --> E[1 case left to judge the cut]
  E -->|old engine| F["proposed: 286 → 12 lines"]
  E -->|now| G["refused: fewer than 5 cases reach the file"]
```

`hifth` is one of the author's repos; `decide` is its skill for putting an open question to a person and recording the answer.

- **The test set:** 12 cases for hifth's `decide` skill, from 7 real uses (1 correction) plus 8
  made up. 4 of them should not fire the skill.
- **First run (with hifth's CLAUDE.md):** every case scored the same with the skill's whole body
  cut. The two possible readings were that the body repeats hifth's CLAUDE.md, which covers
  decisions at length, or that the cases don't reach what the body says.
- **Second run (CLAUDE.md swapped for an empty file):** 9 of 10 screening cases still passed with
  the body cut, so the cases test what Claude does anyway. The engine then judged the whole cut on
  the one case left and proposed deleting the body. That is not evidence; it is one case.
- **Changed:** `weigh.py --min-live-cases` (default 5). When fewer cases than that notice the
  whole body being cut, it writes a "too few cases" report and proposes nothing. If no case
  notices, it writes "nothing tested". Both log `ev=weigh_stopped` and exit 5.
- **What would make the cases bite:** cases whose checks come from what the body says that Claude
  wouldn't do anyway (the house rules), not from general good behaviour. In the first set, 9 of 10
  were the second kind. The next step is to tell the case-writer to aim each case at one
  SKILL.md line Claude would not follow without it, and to check that by running the case once
  with the body cut before keeping it.
- **Side effect seen:** a test run stopped mid-way left a checkout, and the guardrail plugin's
  branch-switch guard counted the killed run as another live session in it for 10 minutes. The
  runner's own cleanup is unaffected. Only a hand cleanup inside that window is refused.
- **Spent in total on decide:** about $162 over 4 runs. Every run is cached, so reports can be
  rebuilt for free.

## Third run: better-aimed cases (2026-12-06)

- **12 new cases**, written to the new brief (each aimed at one house rule of the skill), checked
  once with the skill and once with its body cut, in a hifth checkout with its CLAUDE.md in place.
  48 runs, $28. **None of the 12 scored lower without the body.**
- **Why:** in the runs that should fire the skill, it fired 3 times out of 16. Claude went
  straight to the work, or picked a neighbouring skill (the options-page skill, the issue list).
  A skill's body is read only when the skill fires, so a body that is rarely loaded can't change
  the score. The first two runs had the same problem hidden under it: the cases weren't the only
  weak part.
- **Changed:** `weigh.py --min-fire-rate` (default 0.5). After the first runs of the original
  (and in `--prove`), if the skill fired in fewer than half the runs that should fire it, the
  report says "fires too rarely to weigh" and nothing is cut. Logged as
  `ev=weigh_stopped reason=rarely_fires`.
- **What comes first for a skill like this:** the trigger. Tune the frontmatter description on
  should-fire and near-miss prompts until it fires reliably, the loop skill-creator already has
  (see `docs/research/consolidated.md`). Only then weigh the body. A skill that never fires is a
  finding in itself: either its description is wrong, or the repo's CLAUDE.md already does its job.
- **Spent on decide in all:** about $190 over 5 runs.

## What was actually wrong (found by reading the runs, 2026-12-06)

- **The full skill sat beside every cut version.** The runner copied the version under test into a
  folder named after where it came from (`decide-skill`, or a variant's own folder), not the
  skill's own name. In a repo checkout, the repo's own `decide` folder, with its whole body, was
  still there. So every "body cut" run could still load the whole skill, and all three runs in the
  hifth checkout (about $187) measured nothing. Runs in an empty folder were not affected.
  Fixed: the copy goes in under the `name:` in its frontmatter and replaces the repo's copy. The
  test builds a repo with its own copy and checks that only one is there. Cached runs are keyed on
  a runner version (now 2), so none of the bad runs is reused.
- **Most should-fire cases asked about things not in the repo** ("the swipe-hint row", "the
  margin-notes page"). Claude rightly said it couldn't find them and stopped, with or without the
  skill. The case-writer is now told to ask for new work, and to name only files the skill names
  as fixed parts of the repo.
- **Saving files was refused** in some runs, since `claude -p` asks before writing and nobody
  answers. A run that needs to write needs `--allow-tools Edit Write` (safe in a throwaway checkout).
- **So the earlier explanations ("the repo's CLAUDE.md already says it", "the cases test what
  Claude does anyway", "the skill rarely fires") are not established.** The fire rate was measured
  with two copies of the skill present. The guards added on the way (at least 5 cases must notice
  the body, the skill must fire in half the runs that should fire it) stay, because they are right
  whatever the cause.

## With the runner fixed (2026-12-07)

- 12 new-work cases, in a hifth checkout, Edit and Write allowed, 2 runs each with and without
  the body: **decide fired in 12 of 16 runs that should fire it** (the earlier 3 of 16 was the
  two-copies bug).
- **The body barely moves the score on these cases.** 5 of 12 score lower without it, but 4 of
  the 5 are held-back cases, and the drops are small (1.0 to 0.83, 0.75 to 0.5) next to the noise
  of 2 runs. One of them is a near miss that shouldn't fire at all, so that drop is noise. Only 1
  screening case drops (0.33 to 0), so a trim would stop at "too few cases".
- **Stopped here on cost grounds** (owner, 2026-12-07: 2–3 runs per test, cost-effective). decide's
  likely reading is that hifth's CLAUDE.md and the repo's existing pages carry most of what its
  body says. Proving that needs many more runs, which this question isn't worth. Cost of the fixed
  check: about $30, almost all from the earlier failed starts being rerun.
