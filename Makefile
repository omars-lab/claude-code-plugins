.DEFAULT_GOAL := help

help: ## List the make targets
	@grep -E '^[a-zA-Z_.-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

install-hooks: ## Switch on the committed git hooks in .githooks (once per clone)
	@git config core.hooksPath .githooks && echo "git hooks on: .githooks"

pre-commit: ## What the pre-commit hook runs: gitleaks over the staged changes
	@command -v gitleaks >/dev/null 2>&1 || { echo "BLOCKED: gitleaks is not installed (brew install gitleaks)"; exit 1; }
	@gitleaks git --pre-commit --staged --redact --no-banner .

secret-scan: ## Scan the whole git history for secrets (CI runs this)
	@command -v gitleaks >/dev/null 2>&1 || { echo "gitleaks is not installed: brew install gitleaks"; exit 1; }
	@gitleaks git --redact --no-banner --log-opts='--all --full-history' .

.PHONY: help install-hooks pre-commit secret-scan
