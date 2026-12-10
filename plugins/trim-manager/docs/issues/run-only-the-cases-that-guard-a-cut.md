# A cut runs only the cases that guard it

| how a cut is checked | global CLAUDE.md estimate |
|---|---|
| every screening case, every cut (first build) | $214–$6,487 on Opus |
| only the cases whose `protects` names text in the unit | 37 of 48 units looked unguarded |
| …or a heading above it | $276–$538 on Sonnet, 0 unguarded |

- **Why:** a case can only notice a cut to text it depends on. Running all 23 cases for each of
  ~300 units mostly bought runs that couldn't move.
- **Snag found on the way:** cases point at a rule by its heading. A section holding one protected
  sentence (secrets, privacy) is split into its paragraphs, and those don't contain the heading,
  so they looked unguarded. Now a case that names a heading guards everything under it.
- **What it means for the labels:** a unit with no guarding case is `untested` and gets no runs.
  That was already the rule: an unguarded cut is never made.
- **What still costs:** two baseline rounds over all screening cases, and the final check (the
  original and all cuts, guarding plus held-back cases, at `--confirm-runs`). For the global file
  these are most of the bill. Cheaper levers: Sonnet as the model under test, and
  `--confirm-runs 5`.
