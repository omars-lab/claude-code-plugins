#!/usr/bin/env python3
"""first-run.sh with every outside command stubbed: no Docker, LastPass, Cloudflare or real key."""
import os
import pty
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "first-run.sh"
STUBS = {
    "docker": "exit 0",
    "lpass": '''case "$1" in
 status) [ -z "${NO_LOGIN:-}" ] ;;
 show) [ -f "$BOX/note" ] && cat "$BOX/note" ;;
 add) cat > "$BOX/note"; echo backup >> "$BOX/log" ;;
esac''',
    # A plain file stands in for the encrypted one.
    "dotenvx": '''case "$1" in
 get) sed -n "s/^$2=//p" "$4" | grep . ;;
 set) echo "$2=$3" >> "$5"; echo unlock > "$7" ;;
esac''',
    "make": '''t="$2"; echo "$t" >> "$BOX/log"
case "$t" in
 tokens-apply) [ -n "${DECLINE:-}" ] || printf 'CF_READ_TOKEN=made-up-1\\nCF_DNS_TOKEN=made-up-2\\n' >> "$TOKENS_ENV_FILE" ;;
 tokens-check) [ -z "${BAD_TOKEN:-}" ] ;;
esac''',
}
TF = '''locals {
  user_tokens = {
    read = {
      name = "r"
      env  = "CF_READ_TOKEN"
    }
    dns = {
      name = "d"
      env  = "CF_DNS_TOKEN"
    }
  }
}
'''


class FirstRun(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.box = Path(t.name)
        (self.box / "bin").mkdir()
        for name, body in STUBS.items():
            p = self.box / "bin" / name
            p.write_text(f"#!/bin/bash\n{body}\n")
            p.chmod(0o755)
        subprocess.run(["git", "init", "-q", str(self.box)], check=True)
        (self.box / ".gitignore").write_text(".env\n.env.keys\n")
        (self.box / "tokens.tf").write_text(TF)
        self.envf = self.box / ".env"

    def run_it(self, tty=True, **extra):
        env = {**os.environ, "PATH": f"{self.box}/bin:{os.environ['PATH']}", "BOX": str(self.box),
               "TOKENS_ENV_FILE": str(self.envf), "TOKENS_TF_DIR": str(self.box), "TOKENS_ACCOUNT_VAR": "CF_ACCOUNT_ID",
               "TOKENS_ACCOUNT_ID": "acc", "TOKENS_KEYS_ITEM": "note", "MAKE": "make", **extra}
        master, slave = pty.openpty()
        try:
            r = subprocess.run(["bash", str(SCRIPT)], env=env, text=True, capture_output=True, timeout=30,
                               stdin=slave if tty else subprocess.DEVNULL)
        finally:
            os.close(master)
            os.close(slave)
        return r.returncode, r.stdout + r.stderr

    def log(self):
        p = self.box / "log"
        return p.read_text().split() if p.exists() else []

    def test_makes_backs_up_and_tries_the_tokens(self):
        rc, out = self.run_it(TOKENS_TRY='echo tried >> "$BOX/log"')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.log(), ["tokens-passphrase", "backup", "tokens-apply", "tokens-check", "tried"])
        self.assertNotIn("made-up", out)
        self.assertEqual(self.envf.stat().st_mode & 0o077, 0)

    def test_running_again_keeps_the_same_backup(self):
        self.run_it()
        rc, out = self.run_it()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.log().count("backup"), 1)

    def test_stops_before_anything_changes(self):
        for kw, words in (({"tty": False}, "own terminal"), ({"NO_LOGIN": "1"}, "lpass login"),
                          ({"TOKENS_KEYS_ITEM": ""}, "TOKENS_KEYS_ITEM")):
            rc, out = self.run_it(**kw)
            self.assertEqual(rc, 2, out)
            self.assertIn(words, out)
        self.assertFalse(self.envf.exists())

    def test_never_starts_over_a_backed_up_key(self):
        (self.box / "note").write_text("older\n")
        rc, out = self.run_it()
        self.assertEqual(rc, 2, out)
        self.assertFalse(self.envf.exists())
        self.assertEqual((self.box / "note").read_text(), "older\n")

    def test_a_different_backup_stops_before_the_seed(self):
        self.envf.write_text("CF_ACCOUNT_ID=acc\n")
        (self.box / ".env.keys").write_text("unlock\n")
        (self.box / "note").write_text("older\n")
        rc, out = self.run_it()
        self.assertEqual(rc, 2, out)
        self.assertNotIn("tokens-apply", self.log())

    def test_a_declined_plan_or_a_failed_try_is_a_failure(self):
        rc, out = self.run_it(DECLINE="1")
        self.assertEqual(rc, 1, out)
        self.assertIn("CF_READ_TOKEN was not made", out)
        self.assertEqual(self.run_it(BAD_TOKEN="1")[0], 1)
        self.assertEqual(self.run_it(TOKENS_TRY="false")[0], 1)


if __name__ == "__main__":
    unittest.main()
