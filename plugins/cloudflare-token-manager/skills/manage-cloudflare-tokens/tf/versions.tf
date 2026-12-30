# Shared provider pin and state encryption for "Cloudflare tokens as code" (cloudflare-token-manager:
# manage-cloudflare-tokens). tofu.sh copies it into the repo's token folder as zz-managed-versions.tf.
#
# Run it only through make (tokens-plan, tokens-apply, tokens-rotate): tofu.sh runs
# OpenTofu in Docker, passes every secret by NAME (never on a command line), keeps debug logs off,
# and moves new token values into .env on stdin.

terraform {
  required_version = ">= 1.8.0"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.30"
    }
  }

  # The state holds every token value this config makes, so it is encrypted before it is written,
  # and the plan file too. "enforced" refuses to read or write either one unencrypted.
  # The passphrase is TOFU_STATE_PASSPHRASE in .env (dotenvx-encrypted; its key, .env.keys, is
  # backed up in LastPass). The state (terraform.tfstate) is NOT in git, as is standard: it
  # lives in the main checkout and is backed up to LastPass (make tokens-state-push / -pull).
  encryption {
    key_provider "pbkdf2" "state" {
      passphrase = var.state_passphrase
    }
    method "aes_gcm" "state" {
      keys = key_provider.pbkdf2.state
    }
    state {
      method   = method.aes_gcm.state
      enforced = true
    }
    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }
}

# Authenticates with CLOUDFLARE_API_TOKEN from the environment: CF_READ_TOKEN for a plan (it can
# read the token rows), a short-lived seed token for apply (it can write them).
provider "cloudflare" {}

variable "state_passphrase" {
  description = "Encrypts the state and plan files. From TOFU_STATE_PASSPHRASE in .env."
  type        = string
  sensitive   = true
}

variable "account_id" {
  description = "The Cloudflare account. From the .env variable the repo names (TOKENS_ACCOUNT_VAR, default CF_ACCOUNT_ID)."
  type        = string
}

variable "user_id" {
  description = "The Cloudflare user id (not secret). From CF_USER_ID in .env; tofu.sh fills it the first time."
  type        = string
}
