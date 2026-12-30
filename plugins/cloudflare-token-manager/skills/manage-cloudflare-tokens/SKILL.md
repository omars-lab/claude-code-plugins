---
name: manage-cloudflare-tokens
description: Cloudflare API tokens as code, shared by every repo. One short-lived seed token, typed by the person at a hidden prompt and never saved, lets OpenTofu make, change, rotate and delete every other token a repo declares in its tokens.tf (user tokens, account tokens, and one-bucket R2 tokens whose S3 key pair is written to .env). New values go straight into the repo's dotenvx .env; the encrypted state is backed up to LastPass. Use when someone says "make a Cloudflare token", "a token that makes the other tokens", "rotate the Cloudflare token", "R2 access key by script", "tokens as code", "tokens-plan", "tokens-apply", "audit the Cloudflare tokens", or a repo needs its first Cloudflare token. Do NOT use to set up a new Cloudflare account or move a domain, or to type, paste or read a token value yourself.
---

# Manage Cloudflare tokens

A repo lists every Cloudflare token it needs in one file, `tokens.tf`: its name, what it may do,
and which `.env` variable gets its value. OpenTofu makes the live tokens match that file. The person
starts each change with a **seed token** that lives at most a week; nothing else needs a dashboard
click.

**Claude never types, pastes, reads or prints a token value.** Claude runs only `make tokens-plan`,
`make tokens-check` and `make tokens-audit`. The person runs `tokens-first-run`, `tokens-apply`, `tokens-rotate` and
`tokens-import` in their own terminal (not with `!`, which would put what they type into the chat).

## How it works

```mermaid
flowchart LR
  P["Person, own terminal:<br/>seed token, a week at most"] -- "hidden prompt, never saved" --> T["tofu.sh apply<br/>(OpenTofu in Docker)"]
  F["repo: tokens.tf<br/>(locals only)"] --> T
  C["this skill: tf/core.tf<br/>+ tf/versions.tf"] -- "copied in each run" --> T
  T --> E[(".env (dotenvx)<br/>one variable per value")]
  T --> S[("terraform.tfstate, encrypted,<br/>not in git, LastPass copy")]
  T -. "offers to delete the seed" .-> P
```

- **The seed** comes from the dashboard template "Create Additional Tokens" (User > API Tokens >
  Edit). `tofu.sh` refuses one that lives more than 7 days (the dashboard offers a week), offers to delete it however the run ends (an exit trap), checks it with Cloudflare's verify
  call, and at the end, also after a failure, offers to delete it. It is a master key.
- **The shared core** (`tf/core.tf`) holds the resources, the permission lookup and the outputs. The
  repo's `tokens.tf` holds only a `locals` block. `tofu.sh` copies the core in as
  `zz-managed-core.tf` and `zz-managed-versions.tf` before each run (the repo git-ignores them).
- **Permissions are looked up by name and level**, never by a hard-coded id. A name that matches no
  group, or more than one, stops the plan.
- **Values never show.** Secrets reach Docker by name only, curl reads its header on stdin, debug
  logs are off, and a new value goes from `tofu output` into dotenvx on stdin.
- **The state** holds the values, so OpenTofu encrypts it (`TOFU_STATE_PASSPHRASE` in `.env`). It is
  not in git. Before every run `tofu.sh` makes the local copy and the LastPass copy the same (the
  newer one wins; two different states stop the run).

## Scripts — when to use each

| Script | What it does | When | Command |
|---|---|---|---|
| `tokens.mk` | The make targets below, for a repo to include | Once, when a repo adopts this | see "Adopt it in a repo" |
| `scripts/first-run.sh` | A repo's first tokens in one command: env file, account id, passphrase, LastPass backup of the unlock key, the seed and apply, then a try of each token. Carries on when run again | Once, when a repo adopts this | `make tokens-first-run` (person, own terminal) |
| `scripts/tofu.sh plan` | What OpenTofu would change (read token only) | Any time; Claude may run it | `make tokens-plan` |
| `scripts/tofu.sh apply` | Asks for the seed, plans, asks, applies, saves new values into `.env`, backs up the state, offers to delete the seed | After a change to `tokens.tf` is merged | `make tokens-apply` (person, own terminal) |
| `scripts/tofu.sh rotate <key>` | A new value for one token (`user.<k>`, `account.<k>`, `r2.<k>`); the new one exists before the old one is deleted | A lost or leaked value | `make tokens-rotate TOKEN=user.read` (person) |
| `scripts/tofu.sh import` | Adopts live user tokens that `.env` already holds, if their row names match `tokens.tf` | Once, when a repo had hand-made tokens | `make tokens-import` |
| `scripts/tofu.sh passphrase` | Makes `TOFU_STATE_PASSPHRASE` in `.env` if missing; never shown | Once, first set-up | `make tokens-passphrase` |
| `scripts/tokens_health.py check` | Each token active, and not ending within 30 days | Monthly, or when a call fails | `make tokens-check` |
| `scripts/tokens_health.py audit` | Plan shows no change; each variable's dashboard row and end date; long-lived seeds; rows nothing uses, with what each may do and when it was last used | After apply; monthly | `make tokens-audit` |
| `scripts/lastpass-file.sh` | Backs up, restores or checks one file as a LastPass secure note | Through the state targets | `make tokens-state-push` / `-pull` / `-status` |
| `scripts/lib/tokens_file.py` | Reads `tokens.tf` into names (never values) | Used by import, check and audit | `python3 scripts/lib/tokens_file.py <tokens.tf>` |
| `scripts/tests/*` | Guards, state sync, parser, health (offline) | After any change here | `python3 -m unittest test_tokens test_first_run`, `bash test-tofu-guards.sh`, `bash test-tofu-state-sync.sh`, in `scripts/tests/` |

## The seed, step by step (the person)

1. Open the Cloudflare dashboard. Go to My Profile > API Tokens > Create Token.
2. Pick the template "Create Additional Tokens".
3. Keep the end date it offers (a week), or pick a sooner one. Create the token. Copy it.
4. In your own terminal, in the repo, run `make tokens-apply`.
5. Paste the seed at the prompt. Nothing shows while you paste.
6. Read the plan. Type `y` to apply it, or press Enter to stop.
7. When it asks "Delete the seed token now?", press Enter. The seed is deleted.

An account token (`account_tokens`) needs a seed that also has Account > Account API Tokens > Edit.
The template does not give that; add it by hand when the first account token is needed.

## Adopt it in a repo

1. **Ignore the env files.** `.env` and `.env.keys` must both be in the repo's `.gitignore`. The first
   run makes them, encrypted with dotenvx, and stops if git would track either one.
2. **The token file.** Make the token folder (for example `infra/tokens/`) with `tokens.tf` copied
   from `examples/tokens.tf`. Declare all four locals: `expires_on`, `user_tokens`,
   `account_tokens`, `r2_tokens` (use `{}` for an empty map). Declare a **read token** with User >
   API Tokens > Read: plan, import and audit use it.
3. **Ignore the copies and the state.** In the token folder's `.gitignore`:
   `zz-managed-*.tf`, `.terraform/`, `.terraform.lock.hcl`, `.home/`, `terraform.tfstate*`, `*.tfplan`.
   The lock file is ignored on purpose: the provider pin lives in this skill's `tf/versions.tf`, so
   a pin raised here must not clash with a lock committed in each repo.
4. **The Makefile.** Add, near the top:
   ```make
   TOKENS_DIR := infra/tokens
   TOKENS_STATE_ITEM := dotenvx\<group>/<repo>/tofu-tokens-state
   TOKENS_KEYS_ITEM := dotenvx\<group>/<repo>/env-keys
   TOKENS_ACCOUNT_ID := <your Cloudflare account id; not a secret>
   TOKENS_MK ?= $(shell ls -d $(HOME)/.claude/plugins/cache/*/cloudflare-token-manager/*/skills/manage-cloudflare-tokens/tokens.mk 2>/dev/null | sort -V | tail -1)
   ifneq ($(TOKENS_MK),)
   include $(TOKENS_MK)
   else
   tokens-%:
   	@echo "cloudflare-token-manager (with manage-cloudflare-tokens) is not installed: /plugin install cloudflare-token-manager@omars-lab" >&2; exit 2
   endif
   ```
   `TOKENS_AFTER_SAVE` is optional: a command (no single quotes) run after new values are saved,
   for example to copy them to other repos.
5. **First run (the person).** `lpass login <email>`, then `make tokens-first-run`. Then `make tokens-audit`.

### One-bucket R2 tokens (not yet tested live)

An `r2_tokens` entry makes a user token limited to one bucket
(`com.cloudflare.edge.r2.bucket.<account>_default_<bucket>`), usually with "Workers R2 Storage
Bucket Item Write". Its S3 key pair is written to the two variables the entry names:
access key id = the token's id, secret = hex SHA-256 of the token's value (Cloudflare's R2 docs,
"Get S3 API credentials from an API token"). Such a token works only on R2's S3 API (an AWS SDK,
`aws s3`, rclone, LiveSync); Cloudflare's REST API refuses it.

**Not proven yet:** the bucket-level permission lookup (`scope = com.cloudflare.edge.r2.bucket`) and
the key pair have not been tried on a live account. After the first apply, prove it with an S3 list
call on the bucket using the saved pair, and write the result here.

## When to ask

Use `AskUserQuestion` before a change that widens what a token may do (a new permission, a new
account-wide token, an Admin R2 token), and before choosing which Cloudflare account a repo's tokens
live in. Give the options with what each token could reach. A rename, a later end date or a new
read-only permission is a plain PR: no question.

## Task management

```javascript
TaskCreate({ subject: "Declare the tokens in tokens.tf", description: "locals only; a read token included; PR", activeForm: "Declaring tokens" })
TaskCreate({ subject: "Plan", description: "make tokens-plan shows the intended change", activeForm: "Planning" })
TaskCreate({ subject: "Person applies with a seed", description: "make tokens-apply in their own terminal", activeForm: "Waiting on the apply" })
TaskCreate({ subject: "Audit", description: "make tokens-audit exits 0", activeForm: "Auditing" })
```

## Don't

- Don't run `tokens-apply`, `tokens-rotate` or `tokens-import` for the person, and never ask them to
  paste a token into the chat.
- Don't commit `terraform.tfstate`, `*.tfplan` or the `zz-managed-*.tf` copies.
- Don't hard-code a permission group id, an account id, or a LastPass item in this skill.
- Don't make a seed that lives longer than a week; delete it after the run.
