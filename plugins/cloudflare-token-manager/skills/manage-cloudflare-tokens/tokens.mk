# Cloudflare tokens as code: the make targets a repo includes (cloudflare-token-manager: manage-cloudflare-tokens).
#
# In the repo's Makefile, set these, then include this file (SKILL.md, "Adopt it in a repo"):
#   TOKENS_DIR          the folder holding tokens.tf (a locals block only), e.g. infra/tokens
#   TOKENS_STATE_ITEM   the LastPass secure note for the encrypted state
#   TOKENS_ACCOUNT_VAR  optional: the .env variable with the account id   (default CF_ACCOUNT_ID)
#   TOKENS_READ_VAR     optional: the .env variable with the read token   (default CF_READ_TOKEN)
#   TOKENS_ACCOUNT_ID   for tokens-first-run: the account id itself (not secret)
#   TOKENS_KEYS_ITEM    for tokens-first-run: the LastPass secure note for the env file's .env.keys
#   TOKENS_TRY          optional, for tokens-first-run: a command that uses the new tokens (no single quotes)
#   TOKENS_AFTER_SAVE   optional: a command run after new values are saved (e.g. copy them to other repos)
#
# The env file is .env here, or ENV_FILE=<full path> TYPED ON THE COMMAND LINE (from a worktree: the
# main checkout's .env). An ENV_FILE left in the shell is ignored, so it can't send a new value
# somewhere else.

TOKENS_SKILL := $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))
TOKENS_ACCOUNT_VAR ?= CF_ACCOUNT_ID
TOKENS_READ_VAR ?= CF_READ_TOKEN
TOKENS_ENV := $(abspath $(if $(filter command line,$(origin ENV_FILE)),$(ENV_FILE),.env))
TOKENS_DOTENVX = dotenvx run --quiet -f "$(TOKENS_ENV)" -fk "$(dir $(TOKENS_ENV)).env.keys" --
TOKENS_SETTINGS = TOKENS_TF_DIR="$(abspath $(TOKENS_DIR))" TOKENS_STATE_ITEM='$(TOKENS_STATE_ITEM)' \
  TOKENS_ENV_FILE="$(TOKENS_ENV)" TOKENS_ACCOUNT_VAR='$(TOKENS_ACCOUNT_VAR)' TOKENS_READ_VAR='$(TOKENS_READ_VAR)' \
  TOKENS_AFTER_SAVE='$(TOKENS_AFTER_SAVE)'
TOFU = $(TOKENS_SETTINGS) $(TOKENS_DOTENVX) bash "$(TOKENS_SKILL)/scripts/tofu.sh"
TOKENS_HEALTH = $(TOKENS_SETTINGS) $(TOKENS_DOTENVX) python3 "$(TOKENS_SKILL)/scripts/tokens_health.py"
TOKENS_STATE_LPASS = LPASS_ITEM='$(TOKENS_STATE_ITEM)' LPASS_FILE="$(abspath $(TOKENS_DIR))/terraform.tfstate" LPASS_SANITY='"encrypted_data"' \
  bash "$(TOKENS_SKILL)/scripts/lastpass-file.sh"

.PHONY: tokens-first-run tokens-plan tokens-apply tokens-rotate tokens-import tokens-passphrase tokens-check tokens-audit tokens-state-push tokens-state-pull tokens-state-status

tokens-first-run: ## A repo's first tokens in one go: env file, seed, tokens, LastPass backup, a try of each. In your own terminal
	@$(TOKENS_SETTINGS) TOKENS_ACCOUNT_ID='$(TOKENS_ACCOUNT_ID)' TOKENS_KEYS_ITEM='$(TOKENS_KEYS_ITEM)' TOKENS_TRY='$(TOKENS_TRY)' \
	  MAKE="$(MAKE)" bash "$(TOKENS_SKILL)/scripts/first-run.sh"
tokens-plan: ## What the token code would change on Cloudflare (uses the read token; safe to run any time)
	@$(TOFU) plan
tokens-apply: ## Make the tokens match tokens.tf. In your own terminal: asks for a short-lived seed token, shows the plan, asks first, saves new values into .env
	@$(TOFU) apply
tokens-rotate: ## Give one token a new value: TOKEN=user.<key> | account.<key> | r2.<key>. In your own terminal
	@test -n "$(TOKEN)" || { echo "Say which: make tokens-rotate TOKEN=user.<key>" >&2; exit 2; }
	@$(TOFU) rotate "$(TOKEN)"
tokens-import: ## Adopt the live user tokens .env already holds into the token code (once; uses the read token)
	@$(TOFU) import
tokens-passphrase: ## Make TOFU_STATE_PASSPHRASE in .env if it is missing (once; never shown)
	@$(TOFU) passphrase
tokens-check: ## Each token active and not ending within 30 days (names and dates only)
	@$(TOKENS_HEALTH) check "$(abspath $(TOKENS_DIR))/tokens.tf"
tokens-audit: ## The plan shows no change, plus each token's dashboard row, end date, long-lived seeds, and rows nothing here uses
	@# Both halves always run (a plan that cannot start, e.g. no Docker, must not hide an expiring
	@# token or a long-lived seed); the audit's code wins, else the plan's.
	@p=0; $(TOFU) plan --check || p=$$?; \
	  a=0; $(TOKENS_HEALTH) audit "$(abspath $(TOKENS_DIR))/tokens.tf" || a=$$?; \
	  [ "$$a" = 0 ] || exit "$$a"; exit "$$p"
tokens-state-push: ## Back up the encrypted token state to LastPass. Needs: lpass login
	@$(TOKENS_STATE_LPASS) backup
tokens-state-pull: ## Restore the encrypted token state from LastPass (fresh clone, new Mac); keeps any local copy as .before-restore
	@$(TOKENS_STATE_LPASS) restore
tokens-state-status: ## Is the token state backed up in LastPass, and present here?
	@$(TOKENS_STATE_LPASS) status
