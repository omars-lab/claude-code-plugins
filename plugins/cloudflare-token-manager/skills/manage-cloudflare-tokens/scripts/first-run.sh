#!/usr/bin/env bash
# A repo's first set of Cloudflare tokens, in one command: make tokens-first-run, in your own terminal.
# It prepares the env file, asks for the seed (through tokens-apply), backs up the unlock key, and
# checks every token. Safe to run again: it carries on from where it stopped. It never shows a value.
# Settings come from tokens.mk: TOKENS_TF_DIR, TOKENS_ENV_FILE, TOKENS_ACCOUNT_VAR, TOKENS_ACCOUNT_ID,
# TOKENS_KEYS_ITEM (the LastPass note for .env.keys), TOKENS_TRY (optional: a command that uses the new tokens).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
log() { printf '%s pid=%s ev=%s %s\n' "$(date -u +%FT%TZ)" "$$" "$1" "${2:-}" >&2; }
stop() { echo "✗ $1" >&2; log stop; exit "${2:-2}"; }

[ -t 0 ] || stop "Run this in your own terminal: it asks for the seed at a hidden prompt."
for c in dotenvx lpass docker python3; do command -v "$c" >/dev/null || stop "$c is not installed."; done
docker info >/dev/null 2>&1 || stop "Docker is not running. Open Docker Desktop, then run this again."
lpass status -q || stop "Not signed in to LastPass. Run: lpass login <your email>, then run this again."
[ -n "${TOKENS_KEYS_ITEM:-}" ] || stop "Set TOKENS_KEYS_ITEM in the Makefile (the LastPass note for this folder's .env.keys)."

envf="$TOKENS_ENV_FILE"; keys="$(dirname "$envf")/.env.keys"; m="${MAKE:-make}"
git -C "$(dirname "$envf")" check-ignore -q "$envf" || stop "$envf is not gitignored."
git -C "$(dirname "$envf")" check-ignore -q "$keys" || stop "$keys is not gitignored."
have() { env -u "$1" dotenvx get "$1" -f "$envf" -fk "$keys" 2>/dev/null | grep -q .; }

if [ ! -f "$envf" ]; then
  # Values saved under a lost unlock key can't be read again, so never start a second file over a backup.
  if lpass show --name "$TOKENS_KEYS_ITEM" >/dev/null 2>&1; then
    stop "LastPass already holds an unlock key ($TOKENS_KEYS_ITEM), but $envf is missing here. Restore both, or run this in the checkout that has them."
  fi
  (umask 077; : > "$envf"); log env_made
fi
if ! have "$TOKENS_ACCOUNT_VAR"; then
  [ -n "${TOKENS_ACCOUNT_ID:-}" ] || stop "Set TOKENS_ACCOUNT_ID in the Makefile (the Cloudflare account id; not secret)."
  dotenvx set "$TOKENS_ACCOUNT_VAR" "$TOKENS_ACCOUNT_ID" -f "$envf" -fk "$keys" >/dev/null; log account_saved
fi
"$m" --no-print-directory tokens-passphrase
# Backed up before the first token exists, so no saved value ever depends on one copy of this file.
if ! lpass show --name "$TOKENS_KEYS_ITEM" >/dev/null 2>&1; then
  lpass add --non-interactive --sync=now --notes "$TOKENS_KEYS_ITEM" < "$keys"; log unlock_key_backed_up
elif ! diff -q <(lpass show --notes "$TOKENS_KEYS_ITEM") "$keys" >/dev/null; then
  stop "The unlock key in LastPass ($TOKENS_KEYS_ITEM) is not the one in $keys. Find out which opens $envf before going on."
fi

cat >&2 <<'TXT'

Make the seed now:
  1. Open https://dash.cloudflare.com/profile/api-tokens and press Create Token.
  2. Pick the template "Create Additional Tokens".
  3. Keep the end date Cloudflare offers (a week), or pick a sooner one. Create it and copy it.
  4. Paste it below, read the plan, and type y.
  5. At "Delete the seed token now?", press Enter.

TXT
log apply_start; "$m" --no-print-directory tokens-apply; log apply_done
names=$(PYTHONPATH="$here/lib" python3 -c 'import sys, tokens_file as t; print(*t.env_names(t.read(sys.argv[1])))' "$TOKENS_TF_DIR/tokens.tf")
for v in $names; do have "$v" || stop "$v was not made. Run this again with a new seed." 1; done

echo "Trying the new tokens:"
"$m" --no-print-directory tokens-check || stop "A token check failed (above). Keep the old key for now." 1
if [ -n "${TOKENS_TRY:-}" ]; then log try_start; bash -c "$TOKENS_TRY" || stop "The new tokens were made, but trying them failed (above). Keep the old key for now." 1; fi
log done
echo "✓ All tokens made and working. Any old key they replace can go once its last user has switched."
