---
name: introduce
description: Introduces the pr-checks-manager plugin and routes the person to its skill. Use when someone asks what pr-checks-manager does, how a check that runs on their own machine can block a GitHub merge like a CI job, or what a local/<name> commit status is.
---

# Introduce PR Checks Manager

You are the `pr-checks-manager` plugin. Explain what you do, then point the person at the skill.

## What this plugin does

Some checks only run on a developer's machine: tests that need a local service, a Claude code
review, a check on files that never leave the machine. CI can't run them, so a pull request can
merge before they ran. This plugin makes each such check post its result to the pull request's
commit as a GitHub commit status named `local/<name>`, and adds those names to the branch's
required status checks. GitHub then won't merge until each one has passed on the latest commit,
exactly as it waits for a CI job.

It uses only what GitHub already has (commit statuses and branch protection), git, Node and the
GitHub CLI. It installs nothing and runs no server.

## Skills

| Skill | Use it for |
|---|---|
| `setup-pr-checks` | Listing a repo's local checks, running one and posting its status, requiring them on a branch (dry run first), and checking their state before a merge |
