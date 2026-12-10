# Test runs reached the real machine

**What happened (2026-12-07).** To stop test runs being refused the tools a rule is about, the
runner was told to allow plain `Bash`, `Write` and `Edit`, on the belief that a run in a fresh temp
folder is harmless. It is not: a shell command or an absolute path reaches anywhere the user can.
A test asking for "a small nightly job on my Mac" made several runs write scripts and launch-agent
files into the home folder, and one loaded a real launch agent (scheduled nightly). Runs going at
the same time also read each other's files, which muddied their results. Found by searching every
saved run for writes outside its folder; everything the runs left was removed the same day.

**What changed.**
- Shell commands run in Claude Code's own sandbox (`sandbox.enabled`, no unsandboxed escape),
  which lets them write only inside the run folder. Checked with a marker file: a shell write and a
  file-tool write to the home folder were both blocked, a write inside the folder went through.
- `Write`, `Edit`, `MultiEdit` and `NotebookEdit` are passed as `Tool(./**)`, scoped to the folder.
- A test whose subject is the machine itself (a background task, a GUI app) is rewritten to be about
  a project folder, or to ask for the plan in a file; what only a real machine can show is noted.

**Why not override HOME or use a container?** The sandbox is Claude Code's standard switch for
this and kept sign-in working; a container is heavier than the need.
