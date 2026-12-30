"""Tests for tokens_file.py (reading a repo's tokens.tf), tokens_health.py (check and audit with a
made-up Cloudflare API) and the shared core's fixed addresses. Offline; made-up names only."""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts" / "lib"))
sys.path.insert(0, str(SKILL / "scripts"))
import tokens_file  # noqa: E402
import tokens_health  # noqa: E402

EXAMPLE = SKILL / "examples" / "tokens.tf"
OLD_SHAPE = '''
locals {
  expires_on = "2027-01-01T00:00:00Z"
  user_tokens = {
    write = {
      name    = "managed · sample write (CF_TOKEN)"
      env     = "CF_TOKEN"
      user    = []
      account = ["Pages Write"]
      zone    = ["DNS Write"]
    }
  }
  # Example only:
  #   later = {
  #     name    = "later (LATER_TOKEN)"
  #     env     = "LATER_TOKEN"
  #   }
  account_tokens = {
    ci = {
      name    = "sample ci (CI_TOKEN)"
      env     = "CI_TOKEN"
      account = ["Pages Write"]
      zone    = []
    }
  }
  r2_tokens = {}
}
'''


class TokensFile(unittest.TestCase):
    def test_example_has_user_and_r2(self):
        t = tokens_file.read(str(EXAMPLE))
        self.assertEqual(set(t["user"]), {"read", "r2_admin"})
        self.assertEqual(t["user"]["read"]["env"], "CF_READ_TOKEN")
        self.assertEqual(t["r2"]["app_bucket"], {
            "name": "managed · example-repo R2 app-bucket (R2_ACCESS_KEY_ID)",
            "env_id": "R2_ACCESS_KEY_ID", "env_secret": "R2_SECRET_ACCESS_KEY", "bucket": "app-bucket"})
        self.assertEqual(t["account"], {})
        self.assertEqual(tokens_file.env_names(t),
                         ["CF_READ_TOKEN", "CF_R2_ADMIN_TOKEN", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"])

    def test_sections_and_comments(self):
        with tempfile.NamedTemporaryFile("w", suffix=".tf", delete=False) as f:
            f.write(OLD_SHAPE)
        self.addCleanup(os.unlink, f.name)
        t = tokens_file.read(f.name)
        self.assertEqual(list(t["user"]), ["write"])
        self.assertEqual(list(t["account"]), ["ci"])           # given to the map it sits in
        self.assertNotIn("later", t["user"])                    # commented example ignored
        self.assertEqual(t["r2"], {})


class Core(unittest.TestCase):
    def test_addresses_and_ordering_kept(self):
        core = (SKILL / "tf" / "core.tf").read_text()
        for want in ('resource "cloudflare_api_token" "user"', 'resource "cloudflare_account_token" "account"',
                     'resource "cloudflare_api_token" "r2"', 'for level in ["account", "zone", "user"]',
                     "create_before_destroy = true", "sha256(t.value)", '_${each.value.bucket}"'):
            self.assertIn(want, core)
        self.assertNotRegex(core, r"[0-9a-f]{32}")  # no hard-coded account or token id


class Health(unittest.TestCase):
    """check/audit against a made-up API: no network."""

    def setUp(self):
        self.rows = {
            "id-read": {"id": "id-read", "name": "managed · example-repo read (CF_READ_TOKEN)", "status": "active",
                        "expires_on": "2099-01-01T00:00:00Z", "policies": []},
            "id-admin": {"id": "id-admin", "name": "managed · example-repo R2 admin (CF_R2_ADMIN_TOKEN)",
                         "status": "active", "expires_on": "2099-01-01T00:00:00Z", "policies": []},
            "id-r2": {"id": "id-r2", "name": "managed · example-repo R2 app-bucket (R2_ACCESS_KEY_ID)",
                      "status": "active", "expires_on": "2099-01-01T00:00:00Z", "policies": []},
            "id-seed": {"id": "id-seed", "name": "old seed", "status": "active", "expires_on": None,
                        "policies": [{"effect": "allow", "permission_groups": [{"name": "API Tokens Write"}]}]},
        }
        by_value = {"v-read": "id-read", "v-admin": "id-admin"}

        def fake_get(path, token):
            if path == "/user/tokens/verify":
                tid = by_value.get(token)
                return {"success": bool(tid), "result": self.rows.get(tid, {})}
            if path.startswith("/user/tokens?"):
                return {"success": True, "result": list(self.rows.values()), "result_info": {"total_pages": 1}}
            if path.startswith("/user/tokens/"):
                tid = path.rsplit("/", 1)[1]
                return {"success": tid in self.rows, "result": self.rows.get(tid)}
            return {"success": False}

        self.orig = tokens_health.get
        tokens_health.get = fake_get
        self.addCleanup(setattr, tokens_health, "get", self.orig)
        self.env = {"CF_READ_TOKEN": "v-read", "CF_R2_ADMIN_TOKEN": "v-admin",
                    "R2_ACCESS_KEY_ID": "id-r2", "R2_SECRET_ACCESS_KEY": "secret-not-checked"}
        self.saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.addCleanup(self._restore)

    def _restore(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def run_mode(self, mode):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = tokens_health.main([mode, str(EXAMPLE)])
        return rc, buf.getvalue()

    def test_check_all_healthy(self):
        rc, out = self.run_mode("check")
        self.assertEqual(rc, 0, out)
        self.assertIn("✓ R2_ACCESS_KEY_ID (r2.app_bucket)", out)
        self.assertNotIn("secret-not-checked", out)

    def test_check_flags_expired(self):
        self.rows["id-r2"]["expires_on"] = "2000-01-01T00:00:00Z"
        rc, out = self.run_mode("check")
        self.assertEqual(rc, 1)
        self.assertIn("expired", out)

    def test_audit_flags_long_lived_seed_and_lists_others(self):
        rc, out = self.run_mode("audit")
        self.assertEqual(rc, 1)
        self.assertIn('"old seed" can make tokens and never expires', out)
        for v in self.env.values():
            self.assertNotIn(f" {v} ", out)

    def test_audit_week_long_seed_is_only_noted(self):
        soon = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7, hours=20)
        self.rows["id-seed"]["expires_on"] = soon.strftime("%Y-%m-%dT%H:%M:%SZ")
        rc, out = self.run_mode("audit")
        self.assertEqual(rc, 0, out)
        self.assertIn("(a seed)", out)

    def test_audit_flags_a_seed_that_lives_longer_than_a_week(self):
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=9)
        self.rows["id-seed"]["expires_on"] = later.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(self.run_mode("audit")[0], 1)

    def test_audit_says_what_another_row_may_do_and_its_last_use(self):
        self.rows["id-old"] = {"id": "id-old", "name": "old key", "status": "active", "expires_on": None,
                               "last_used_on": "2026-01-15T08:00:00Z",
                               "policies": [{"effect": "allow", "permission_groups": [{"name": "DNS Write"}]}]}
        out = self.run_mode("audit")[1]
        self.assertIn("last used: 2026-01-15; may do: DNS Write", out)
        self.assertIn("last used: not recorded; may do: API Tokens Write", out)

    def test_audit_wrong_row_name(self):
        del self.rows["id-seed"]
        self.rows["id-admin"]["name"] = "something else"
        rc, out = self.run_mode("audit")
        self.assertEqual(rc, 1)
        self.assertIn("not the row tokens.tf manages", out)

    def test_audit_clean(self):
        del self.rows["id-seed"]
        rc, out = self.run_mode("audit")
        self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main()
