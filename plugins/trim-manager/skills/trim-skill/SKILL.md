---
name: trim-skill
description: Trim one Claude Code skill to what its tests show it needs, end to end - mine past sessions for how the skill is used and corrected, write its test set, weigh every section and sentence of its SKILL.md with claude -p runs, and hand back a report and a proposed diff. Use when asked to "trim this skill", "shorten skill X without breaking it", "which parts of this skill are dead weight", or "condense this skill" (with evidence rather than judgement).
---

# Trim a skill

```mermaid
flowchart LR
  M["/trim-manager:mine-skill-cases"] --> W["/trim-manager:write-evals"] --> J[check-judge] --> P["weigh.py --plan"] --> R[weigh.py] --> D[report + diff → PR]
```

1. **Mine** the uses of the skill in every project it's used in (`/trim-manager:mine-skill-cases`).
2. **Write the test set** (`/trim-manager:write-evals`) into the owning repo's
   `.claude/data/trim-manager/<skill>/cases.jsonl`. Aim for 15–20 cases. Fewer than 8 screening
   cases means too few for a verdict: say so and stop.
3. **Check the judge**, then **estimate** with `weigh.py --plan`. Report the estimate in one line
   and go ahead.
4. **Weigh** in the background (`/trim-manager:weigh-sentences`):
   - a repo skill → `--skill-dir <repo>/.claude/skills/<skill>`;
   - a plugin skill → `--plugin-dir <plugin folder>`, with `--doc` set to that skill's SKILL.md.
5. **Report**:
   - lines before and after, and score before and after;
   - the cost;
   - the units cut;
   - the "untested" list with suggested cases.

   **Review on a page.** The run writes `review.html` next to the report: the
   file as it is, each proposed cut struck through, each shorter wording under its original, and
   every part with its label, score change and the cases guarding it. Each part is its own element,
   so you can point at that part. Open it in a browser:

   ```
   python3 -m webbrowser "file://<absolute path of out>/review.html"
   ```

   The page quotes the file word for word, so never publish it, including to a pull request on a
   public repo. The person says which changes go in, naming the part each remark is about.

   Apply only the changes the person keeps, on a branch in the repo that owns the skill.

Not for the skill's `description:` line. That decides when the skill fires, and skill-creator's
trigger loop tunes it. The frontmatter is never cut here.
