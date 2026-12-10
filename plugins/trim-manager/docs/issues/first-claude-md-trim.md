# The first CLAUDE.md trim: a proposal, read with its margin in mind

```mermaid
flowchart LR
  A["37 test cases<br/>from the rules' own origin stories"] -->|each run with and without the file| B[10 fail without it]
  B --> C["trim: 2 runs per case<br/>48 new runs, $5.63"]
  C --> D["492 → 378 lines proposed"]
  D --> E["final check, all cuts together:<br/>1.00 → 0.86, margin 0.19"]
```

- **Run (2026-12-07):** the owner's global CLAUDE.md, on sonnet, 2 runs per case while screening
  and 3 in the final check (the owner's 2–3 run limit). About $23 in all, including the run that
  found which cases fail without the file.
- **Labels:** 35 parts "not needed", 10 "needed", 23 "untested" (no case touches them; kept),
  plus the protected ones (secrets, privacy, "never commit", kept by rule).
- **What "not needed" means here:** the one to three cases that touch that part still passed with
  it cut. It does not mean the part does nothing. Most parts are guarded by very few cases.
- **The final check dropped from 1.00 to 0.86.** It passed only because 2 runs per case give a
  wide noise margin (0.19). So the combined cut may cost something real that this many runs
  can't tell apart from noise.
- **What was needed, by test:** the side-by-side options rule, the named-launcher rule, the
  "no silent fallback" rule, the "session start vs Stop hook" split, the two-researchers rule, and
  three of the rules' origin-story sentences. The stories behind a rule sometimes carry the rule.
- **Not applied.** The tool proposes; the owner reads the diff and decides.
