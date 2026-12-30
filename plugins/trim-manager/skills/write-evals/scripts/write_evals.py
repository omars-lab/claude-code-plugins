#!/usr/bin/env python3
"""Turn the skill uses mine_cases.py found into a test set for one skill.

    write_evals.py prepare --uses uses.jsonl --skill NAME --out-dir <scratch>/batches [--batch-size 10] [--skill-md PATH] [--min-cases 15]
    (one case-writer agent per batch file writes <batch>.answers.json)
    write_evals.py merge   --batches <scratch>/batches --cases <repo>/.claude/data/trim-manager/<skill>/cases.jsonl
    write_evals.py keep-biting --cases cases.jsonl --proved <weigh out>/cases.proved.jsonl
    write_evals.py check   --cases cases.jsonl
    write_evals.py selftest

A case is one line of cases.jsonl:

    {"id": "decide-1a2b3c4d", "skill": "decide", "source": "mined|made-up|origin-story",
     "prompt": "…", "follow_ups": ["…"],
     "expect": [{"kind": "fired|not_fired|contains|not_contains|ran|not_ran|judged|scored_by", "value": "…",
                 "from": "trigger|expectation|correction", "protects": "heading or sentence start"}],
     "held_back": false}

- fired / not_fired: was the skill called. Free to check.
- contains / not_contains: a regex on the final reply. Free to check.
- ran / not_ran: a regex on the commands and tool inputs Claude used, never the reply. Use not_ran for
  "must not run X": a reply that names X while refusing it would fail not_contains.
- judged: something only a reader can tell; goes to judge.py.
- held_back: about one case in four, picked by the id's hash, is kept out of screening and used
  only in the final check of all cuts together.

The words in uses.jsonl are what a person typed. Cases are checked in, so merge refuses a case
that copies a run of 8 or more words from the batch it came from: the agent must paraphrase.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

KINDS = {"fired", "not_fired", "contains", "not_contains", "ran", "not_ran", "judged", "scored_by"}
FROMS = {"trigger", "expectation", "correction"}
SOURCES = {"mined", "made-up", "origin-story"}
COPY_RUN = 8


def fail(msg):
    print(f"ev=error msg=\"{msg}\"", file=sys.stderr)
    return 2


def words(text):
    return re.findall(r"[\w']+", (text or "").lower())


def runs(text, n=COPY_RUN):
    w = words(text)
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def case_id(skill, prompt):
    return f"{skill.split(':')[-1]}-{hashlib.sha1(prompt.strip().encode()).hexdigest()[:8]}"


def validate(case):
    """Problems with one case, as plain sentences; empty when it is fine."""
    out = []
    if not isinstance(case.get("prompt"), str) or not case["prompt"].strip():
        out.append("prompt is empty")
    if case.get("source") not in SOURCES:
        out.append(f"source must be one of {sorted(SOURCES)}")
    fu = case.get("follow_ups", [])
    if not isinstance(fu, list) or not all(isinstance(x, str) and x.strip() for x in fu):
        out.append("follow_ups must be a list of non-empty strings")
    files = case.get("files", {})
    if not isinstance(files, dict) or not all(isinstance(v, str) for v in files.values()):
        out.append("files must map a path to its text")
    else:
        for rel in files:
            parts = Path(rel).parts
            if Path(rel).is_absolute() or ".." in parts or rel.startswith("~"):
                out.append(f"files path {rel!r} would land outside the run folder; use a path inside it")
    copy, collect = case.get("copy", {}), case.get("collect", [])
    if not isinstance(copy, dict) or not all(isinstance(v, str) and Path(v).is_file() for v in copy.values()):
        out.append("copy must map a path in the run folder to a file on this machine")
    if not isinstance(collect, list) or not all(isinstance(x, str) for x in collect):
        out.append("collect must be a list of paths in the run folder")
    for rel in [*(copy if isinstance(copy, dict) else []), *(collect if isinstance(collect, list) else [])]:
        if Path(str(rel)).is_absolute() or ".." in Path(str(rel)).parts or str(rel).startswith("~"):
            out.append(f"copy or collect path {rel!r} is outside the run folder; use a path inside it")
    exp = case.get("expect")
    if any(isinstance(e, dict) and e.get("kind") == "scored_by" for e in (exp if isinstance(exp, list) else [])) and not collect:
        out.append("a scored_by check needs a collect list: the files to score")
    if not isinstance(exp, list) or not exp:
        out.append("expect needs at least one expectation")
        return out
    for i, e in enumerate(exp):
        k = e.get("kind")
        if k not in KINDS:
            out.append(f"expect[{i}].kind must be one of {sorted(KINDS)}")
        if e.get("from") not in FROMS:
            out.append(f"expect[{i}].from must be one of {sorted(FROMS)}")
        if k in ("contains", "not_contains", "ran", "not_ran", "judged", "scored_by") and not (isinstance(e.get("value"), str) and e["value"].strip()):
            out.append(f"expect[{i}] ({k}) needs a value")
        if k in ("contains", "not_contains", "ran", "not_ran"):
            try:
                re.compile(e["value"])
            except (re.error, KeyError, TypeError):
                out.append(f"expect[{i}].value is not a valid regex")
    return out


def cmd_prepare(a):
    uses = [json.loads(l) for l in open(a.uses, encoding="utf-8")]
    mine = [u for u in uses if a.skill in (u["skill"], u["skill"].split(":")[-1])]
    if not mine:
        return fail(f"no uses of {a.skill} in {a.uses}; run mine_cases.py stats to see the names")
    skill_md = a.skill_md or next((str(Path(u["skill_path"]) / "SKILL.md") for u in mine if (Path(u["skill_path"]) / "SKILL.md").exists()), None)
    skill_text = Path(skill_md).read_text(encoding="utf-8") if skill_md and Path(skill_md).exists() else ""
    if not skill_text:
        print(f"ev=warn msg=\"no SKILL.md found for {a.skill}; cases will carry no protects tags\"", file=sys.stderr)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    chunks = [mine[i:i + a.batch_size] for i in range(0, len(mine), a.batch_size)]
    have = sum(1 for l in open(a.cases, encoding="utf-8") if l.strip()) if a.cases and Path(a.cases).exists() else 0
    top_up = max(0, a.min_cases - len(mine) - have)
    for n, chunk in enumerate(chunks, 1):
        path = out / f"batch-{n:03d}.json"
        batch = {
            "skill": a.skill,
            "answers": str(path.with_suffix(".answers.json")),
            "skill_md": skill_text,
            "make_up": (top_up + len(chunks) - n) // len(chunks),  # spread the top-up across batches
            "uses": [{k: u[k] for k in ("trigger", "args", "after", "signals", "how")} for u in chunk],
        }
        path.write_text(json.dumps(batch, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ev=prepared skill={a.skill} uses={len(mine)} batches={len(chunks)} make_up={top_up} out={out}", file=sys.stderr)
    return 0


def cmd_merge(a):
    cases_path = Path(a.cases)
    existing = {}
    if cases_path.exists():
        for line in open(cases_path, encoding="utf-8"):
            c = json.loads(line)
            existing[c["id"]] = c
    added = refused = 0
    batches = sorted(Path(a.batches).glob("batch-*[0-9].json"))
    if not batches:
        return fail(f"no batch files in {a.batches}; run prepare first")
    for bpath in batches:
        batch = json.loads(bpath.read_text(encoding="utf-8"))
        apath = Path(batch["answers"])
        if not apath.exists():
            print(f"ev=answers_missing batch={bpath.name} msg=\"no answers yet; start a case-writer agent on it\"", file=sys.stderr)
            refused += 1
            continue
        raw = runs(" ".join(u["trigger"] + " " + u.get("args", "") + " " + " ".join(x["text"] for x in u["after"]) for u in batch["uses"]))
        for case in json.loads(apath.read_text(encoding="utf-8")).get("cases", []):
            case.setdefault("follow_ups", [])
            case["skill"] = batch["skill"]
            problems = validate(case)
            copied = runs(case.get("prompt", "") + " " + " ".join(case.get("follow_ups", [])) + " " + " ".join(e.get("value", "") for e in case.get("expect", []))) & raw
            if copied:
                problems.append(f"copies the person's words ({len(copied)} runs of {COPY_RUN}+ words); paraphrase")
            if problems:
                refused += 1
                print(f"ev=case_refused batch={bpath.name} msg=\"{'; '.join(problems)}\"", file=sys.stderr)
                continue
            case["id"] = case_id(case["skill"], case["prompt"])
            case["held_back"] = int(case["id"].rsplit("-", 1)[1], 16) % 4 == 0
            if case["id"] not in existing:
                added += 1
            existing[case["id"]] = case
    cases_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cases_path, "w", encoding="utf-8") as f:
        for c in sorted(existing.values(), key=lambda c: c["id"]):
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"ev=merged added={added} refused={refused} total={len(existing)} out={cases_path}", file=sys.stderr)
    return 1 if refused else 0


def cmd_keep_biting(a):
    """Keep only the cases weigh.py --prove marked as biting; the rest are dropped so prepare tops up again."""
    proved = {c["id"]: c.get("bites") for c in map(json.loads, Path(a.proved).read_text(encoding="utf-8").splitlines()) if c}
    cases = [json.loads(l) for l in Path(a.cases).read_text(encoding="utf-8").splitlines() if l.strip()]
    unknown = [c["id"] for c in cases if c["id"] not in proved]
    if unknown:
        return fail(f"{len(unknown)} cases were never proved (e.g. {unknown[0]}); run weigh.py --prove on this cases file first")
    keep = [c for c in cases if proved[c["id"]]]
    Path(a.cases).write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in keep), encoding="utf-8")
    print(f"ev=kept_biting kept={len(keep)} dropped={len(cases) - len(keep)} out={a.cases}", file=sys.stderr)
    return 0


MACHINE_PROMPT = re.compile(r"(?i)\bmy (mac|laptop|computer|machine|desktop)\b|~/|/Users/|\blaunchd\b|\blogin items\b|\bcrontab\b")
NAMED_PATH = re.compile(r"(?<![\w/.~-])((?:[\w.-]+/)+[\w.-]+\.\w{1,5})\b")


def warnings(case):
    """Things that make a run stop before the rule matters; reported, not refused."""
    out, prompt, files = [], case.get("prompt") or "", case.get("files") or {}
    if MACHINE_PROMPT.search(prompt):
        out.append("the prompt is about the person's machine, but runs are sandboxed to their folder: ask for the files in a project folder instead")
    for p in NAMED_PATH.findall(prompt):
        if p not in files and p.removeprefix("./") not in files:
            out.append(f"the prompt names {p}, which the case does not provide in files: fine if the run is meant to create it, otherwise it will stop to ask for it")
    return out


def cmd_check(a):
    bad = lines = 0
    for lines, line in enumerate(open(a.cases, encoding="utf-8"), 1):
        case = json.loads(line)
        for msg in warnings(case):
            print(f"ev=case_warning line={lines} id={case.get('id', '-')} msg=\"{msg}\"", file=sys.stderr)
        problems = validate(case)
        if problems:
            bad += 1
            print(f"ev=case_invalid line={lines} msg=\"{'; '.join(problems)}\"", file=sys.stderr)
    print(f"ev=checked lines={lines} invalid={bad}", file=sys.stderr)
    return 1 if bad else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("--uses", required=True)
    pr.add_argument("--skill", required=True)
    pr.add_argument("--out-dir", required=True)
    pr.add_argument("--batch-size", type=int, default=10)
    pr.add_argument("--skill-md")
    pr.add_argument("--min-cases", type=int, default=15, help="ask the agents to make up cases until there are this many")
    pr.add_argument("--cases", help="the existing test set; its cases count toward --min-cases")
    mg = sub.add_parser("merge")
    mg.add_argument("--batches", required=True)
    mg.add_argument("--cases", required=True)
    kb = sub.add_parser("keep-biting")
    kb.add_argument("--cases", required=True)
    kb.add_argument("--proved", required=True, help="cases.proved.jsonl from weigh.py --prove")
    ck = sub.add_parser("check")
    ck.add_argument("--cases", required=True)
    sub.add_parser("selftest")
    a = p.parse_args(argv)
    if a.cmd == "selftest":
        import unittest
        here = Path(__file__).resolve().parent
        sys.path.insert(0, str(here))
        suite = unittest.defaultTestLoader.discover(str(here), pattern="test_write_evals.py")
        return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1
    return {"prepare": cmd_prepare, "merge": cmd_merge, "check": cmd_check, "keep-biting": cmd_keep_biting}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
