#!/usr/bin/env python3
"""Report every worktree of a repo and prove which ones are already contained elsewhere.

Read-only: it never removes a worktree or a branch. For each `git worktree list` entry it prints
the branch, whether the tree is dirty, the unpushed count, the PR state (`gh pr list --head`) and a
containment verdict against the kept refs (the base, and any batch branch given with --kept):

  PROVEN ancestor <ref>      the tip is an ancestor of a kept ref
  PROVEN squash <ref> <sha>  a commit on the kept ref has the same tree as the tip
                             (`git diff --stat <tip> <sha>` is empty)
  PROVEN cherry <ref>        every commit since the merge base is patch-equal on the kept ref
                             (`git cherry <ref> <tip> <base>` prints only `-` lines)
  UNPROVEN                   none of the above; a person picks: fold, own PR, or drop after the diff

A worktree is removable only when it is PROVEN, clean, not the main worktree, and no other session
is in it (the caller checks that with `claude-sessions <dir>`; this script cannot see sessions).

Usage:
  audit_worktrees.py --repo <path> [--kept origin/main] [--kept feature/batch] [--json]
  audit_worktrees.py --selftest

Log lines go to stderr as `ev=<name> key=value`.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile


def log(ev, **kw):
    print("ev=%s %s" % (ev, " ".join("%s=%s" % (k, v) for k, v in kw.items())), file=sys.stderr)


def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError("git %s failed in %s: %s" % (" ".join(args), repo, p.stderr.strip()))
    return p


def worktrees(repo):
    out = git(repo, "worktree", "list", "--porcelain").stdout
    items, cur = [], {}
    for line in out.splitlines() + [""]:
        if not line:
            if cur:
                items.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur["path"] = val
        elif key == "HEAD":
            cur["head"] = val
        elif key == "branch":
            cur["branch"] = val.replace("refs/heads/", "", 1)
        elif key in ("detached", "bare", "prunable", "locked"):
            cur[key] = val or True
    if items:
        items[0]["main"] = True
    return items


def resolve(repo, ref):
    p = git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}", check=False)
    return p.stdout.strip() if p.returncode == 0 else None


def containment(repo, tip, kept_refs):
    """Return (verdict, detail) for the first proof found against any kept ref."""
    tip_tree = git(repo, "rev-parse", tip + "^{tree}").stdout.strip()
    for ref in kept_refs:
        ref_sha = resolve(repo, ref)
        if ref_sha is None:
            raise RuntimeError("kept ref %r does not resolve in %s; fetch it or drop --kept %s"
                               % (ref, repo, ref))
        if git(repo, "merge-base", "--is-ancestor", tip, ref_sha, check=False).returncode == 0:
            return "PROVEN", "ancestor %s" % ref
        base = git(repo, "merge-base", tip, ref_sha, check=False).stdout.strip()
        if not base:
            continue
        for sha in git(repo, "rev-list", "%s..%s" % (base, ref_sha)).stdout.split():
            if git(repo, "rev-parse", sha + "^{tree}").stdout.strip() == tip_tree:
                return "PROVEN", "squash %s %s" % (ref, sha[:10])
        cherry = git(repo, "cherry", ref_sha, tip, base).stdout.split("\n")
        cherry = [c for c in cherry if c.strip()]
        if cherry and all(c.startswith("-") for c in cherry):
            return "PROVEN", "cherry %s (%d commits)" % (ref, len(cherry))
    return "UNPROVEN", "not contained in %s" % ", ".join(kept_refs)


def pr_state(path, branch):
    if not shutil.which("gh"):
        return "unknown (gh not installed)"
    p = subprocess.run(["gh", "pr", "list", "--head", branch, "--state", "all",
                        "--json", "number,state,url"], cwd=path, capture_output=True, text=True)
    if p.returncode != 0:
        return "unknown (gh: %s)" % (p.stderr.strip().splitlines() or ["no output"])[0][:80]
    prs = json.loads(p.stdout or "[]")
    if not prs:
        return "none"
    return ", ".join("#%s %s" % (x["number"], x["state"]) for x in prs)


def audit(repo, kept_refs, with_pr=True):
    rows = []
    for wt in worktrees(repo):
        path, branch = wt["path"], wt.get("branch")
        row = {"path": path, "branch": branch or "(detached)", "main": bool(wt.get("main"))}
        if wt.get("prunable") or not os.path.isdir(path):
            row.update(dirty="missing", unpushed="-", pr="-", verdict="PRUNABLE",
                       detail="folder gone; `git worktree prune` clears it")
            rows.append(row)
            continue
        status = git(path, "status", "--porcelain").stdout
        row["dirty"] = "dirty (%d)" % len(status.splitlines()) if status.strip() else "clean"
        up = git(path, "rev-parse", "--abbrev-ref", "@{u}", check=False)
        if up.returncode == 0:
            row["unpushed"] = git(path, "rev-list", "--count", "@{u}..HEAD").stdout.strip()
        else:
            row["unpushed"] = "no upstream"
        row["pr"] = pr_state(path, branch) if (with_pr and branch) else "-"
        verdict, detail = containment(repo, wt["head"], kept_refs)
        row["verdict"], row["detail"] = verdict, detail
        row["removable"] = (verdict == "PROVEN" and row["dirty"] == "clean" and not row["main"])
        if row["main"]:
            row["detail"] += "; main worktree, never removed"
        rows.append(row)
        log("worktree", path=path, branch=row["branch"], verdict=verdict)
    return rows


def print_table(rows):
    cols = ["path", "branch", "dirty", "unpushed", "pr", "verdict", "detail"]
    print("| " + " | ".join(cols) + " | removable |")
    print("|" + "---|" * (len(cols) + 1))
    for r in rows:
        print("| " + " | ".join(str(r.get(c, "")) for c in cols)
              + " | %s |" % ("yes" if r.get("removable") else "no"))


# ---------------------------------------------------------------- selftest

def _sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


def _commit(cwd, name, text, msg):
    with open(os.path.join(cwd, name), "w") as f:
        f.write(text)
    _sh(cwd, "git", "add", name)
    _sh(cwd, "git", "commit", "-qm", msg)


def selftest():
    tmp = tempfile.mkdtemp(prefix="audit-wt-")
    try:
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        _sh(repo, "git", "init", "-q", "-b", "main")
        _sh(repo, "git", "config", "user.email", "t@example.com")
        _sh(repo, "git", "config", "user.name", "t")
        _commit(repo, "a.txt", "a\n", "base")

        def wt(name):
            p = os.path.join(tmp, name)
            _sh(repo, "git", "worktree", "add", "-q", "-b", name, p, "main")
            return p

        merged = wt("merged")                 # ancestor: fast-forwarded into main
        _commit(merged, "m.txt", "m\n", "m")
        picked = wt("picked")                 # cherry: same patch, different tree on main
        _commit(picked, "p.txt", "p\n", "p")
        open_wt = wt("open")                  # unproven
        _commit(open_wt, "o.txt", "o\n", "o")
        dirty = wt("dirty")                   # proven but dirty: not removable
        with open(os.path.join(dirty, "scratch.txt"), "w") as f:
            f.write("x\n")

        _sh(repo, "git", "merge", "-q", "--ff-only", "merged")
        _commit(repo, "z.txt", "z\n", "later work on main")
        _sh(repo, "git", "cherry-pick", "picked")

        rows = {os.path.basename(r["path"]): r for r in audit(repo, ["main"], with_pr=False)}
        checks = [
            (rows["repo"]["removable"] is False, "main worktree is never removable"),
            (rows["merged"]["detail"].startswith("ancestor"), "merged is an ancestor"),
            (rows["picked"]["detail"].startswith("cherry"), "picked is proven by git cherry"),
            (rows["open"]["verdict"] == "UNPROVEN", "open is unproven"),
            (rows["open"]["removable"] is False, "unproven is not removable"),
            (rows["dirty"]["verdict"] == "PROVEN" and rows["dirty"]["removable"] is False,
             "a dirty worktree is not removable even when proven"),
        ]
        # A squash whose tree equals the tip: the branch was up to date with main when squashed.
        sq = wt("squashed")
        _commit(sq, "s1.txt", "1\n", "s1")
        _commit(sq, "s2.txt", "2\n", "s2")
        _sh(repo, "git", "merge", "-q", "--squash", "squashed")
        _sh(repo, "git", "commit", "-qm", "squash")
        verdict, detail = containment(repo, resolve(repo, "squashed"), ["main"])
        checks.append((detail.startswith("squash"), "a squash with an equal tree is proven (%s)" % detail))
        try:
            containment(repo, resolve(repo, "open"), ["no-such-ref"])
            checks.append((False, "a missing kept ref fails loud"))
        except RuntimeError:
            checks.append((True, "a missing kept ref fails loud"))
        failed = [m for ok, m in checks if not ok]
        for ok, m in checks:
            print("%s %s" % ("ok  " if ok else "FAIL", m))
        if failed:
            print("selftest: %d failed" % len(failed))
            return 1
        print("selftest: %d passed" % len(checks))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--kept", action="append",
                    help="a ref that work counts as contained in (repeatable; default origin/HEAD)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-pr", action="store_true", help="skip the gh lookup")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    kept = a.kept
    if not kept:
        p = git(a.repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False)
        if p.returncode != 0:
            print("No --kept given and origin/HEAD is not set. Pass the base, e.g. --kept origin/main.",
                  file=sys.stderr)
            return 2
        kept = [p.stdout.strip()]
    try:
        rows = audit(a.repo, kept, with_pr=not a.no_pr)
    except RuntimeError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rows, indent=2))
    else:
        print_table(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
