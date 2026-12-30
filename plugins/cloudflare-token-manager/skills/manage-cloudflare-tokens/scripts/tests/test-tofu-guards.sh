#!/usr/bin/env bash
# Contract tests for tofu.sh's guards: the checks that run BEFORE Docker or the network, so a
# mistake stops with exit 2 and nothing changes. What must hold:
#   - it runs only through make (TOKENS_ENV_FILE set) and with a token folder holding tokens.tf;
#   - the env file must be called .env and be gitignored where it sits;
#   - apply and rotate refuse with no terminal (the seed is typed at a hidden prompt);
#   - rotate names a token key, nothing else;
#   - tokens.tf holds only locals, and the copied core is gitignored.
# Offline: no Docker, no Cloudflare call is reached.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
TOFU="$(cd "$HERE/.." && pwd)/tofu.sh"

pass=0; fail=0
ok()  { printf '  \033[32m✓\033[0m %s\n' "$1"; pass=$((pass+1)); }
bad() { printf '  \033[31m✗\033[0m %s\n' "$1"; fail=$((fail+1)); }

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
git -C "$tmp" init -q
printf '.env\ntf/zz-managed-*.tf\n' > "$tmp/.gitignore"
: > "$tmp/.env"
: > "$tmp/notenv"
mkdir -p "$tmp/tf" && printf 'locals {\n  expires_on = "2027-01-01T00:00:00Z"\n}\n' > "$tmp/tf/tokens.tf"
mkdir -p "$tmp/open" && git -C "$tmp/open" init -q && : > "$tmp/open/.env"   # a .env nothing ignores
mkdir -p "$tmp/old" && printf 'resource "cloudflare_api_token" "user" {}\n' > "$tmp/old/tokens.tf"
mkdir -p "$tmp/noign" && cp "$tmp/tf/tokens.tf" "$tmp/noign/tokens.tf"

# run <env file or ""> <tf dir or ""> args...  ->  $out, $rc (stdin and the terminal cut off)
run() {
  local envf="$1" tfd="$2"; shift 2
  rc=0
  out=$(env -i PATH="$PATH" HOME="$HOME" TOFU_TTY="$tmp/no-terminal" ${envf:+TOKENS_ENV_FILE="$envf"} \
        ${tfd:+TOKENS_TF_DIR="$tfd"} TOFU_STATE_PASSPHRASE=x CF_ACCOUNT_ID=a CF_USER_ID=u TOKENS_STATE_ITEM=i \
        bash "$TOFU" "$@" </dev/null 2>&1) || rc=$?
}

echo "tofu.sh guards:"

run "" "$tmp/tf" plan
[ "$rc" = 2 ] && grep -q "through make" <<<"$out" && ok "refuses to run outside make" || bad "outside make: rc=$rc $out"

run "$tmp/notenv" "$tmp/tf" plan
[ "$rc" = 2 ] && grep -q "called .env" <<<"$out" && ok "refuses an env file not called .env" || bad "not .env: rc=$rc $out"

run "$tmp/missing/.env" "$tmp/tf" plan
[ "$rc" = 2 ] && grep -q "does not exist" <<<"$out" && ok "refuses a .env that does not exist" || bad "missing: rc=$rc $out"

run "$tmp/open/.env" "$tmp/tf" plan
[ "$rc" = 2 ] && grep -q "not gitignored" <<<"$out" && ok "refuses a .env that is not gitignored" || bad "not ignored: rc=$rc $out"

run "$tmp/.env" "" plan
[ "$rc" = 2 ] && grep -q "TOKENS_TF_DIR" <<<"$out" && ok "refuses a run with no token folder" || bad "no tf dir: rc=$rc $out"

run "$tmp/.env" "$tmp/tf" apply
[ "$rc" = 2 ] && grep -q "No terminal" <<<"$out" && ok "apply with no terminal stops before Docker or the network" || bad "apply no tty: rc=$rc $out"

run "$tmp/.env" "$tmp/tf" rotate 'user.write; rm -rf /'
[ "$rc" = 2 ] && grep -q "Say which token" <<<"$out" && ok "rotate refuses anything but a token key" || bad "rotate key: rc=$rc $out"

run "$tmp/.env" "$tmp/tf" rotate 'r2.app_bucket'
[ "$rc" = 2 ] && grep -q "No terminal" <<<"$out" && ok "rotate accepts an r2.<key> and then needs a terminal" || bad "rotate r2: rc=$rc $out"

run "$tmp/.env" "$tmp/tf" bogus
[ "$rc" = 2 ] && grep -q "usage" <<<"$out" && ok "an unknown command stops with usage" || bad "unknown: rc=$rc $out"

# plan reaches setup -> install_core before Docker; these stop there.
run "$tmp/.env" "$tmp/old" plan
[ "$rc" = 2 ] && grep -q "only a locals block" <<<"$out" && ok "refuses a tokens.tf that still defines resources" || bad "old tokens.tf: rc=$rc $out"

run "$tmp/.env" "$tmp/noign" plan
[ "$rc" = 2 ] && grep -q "zz-managed" <<<"$out" && ok "refuses when the copied core would not be gitignored" || bad "core not ignored: rc=$rc $out"

out2=$(env -i PATH="$PATH" HOME="$HOME" TOKENS_ACCOUNT_VAR='x; rm' TOKENS_ENV_FILE="$tmp/.env" TOKENS_TF_DIR="$tmp/tf" bash "$TOFU" plan </dev/null 2>&1); rc2=$?
[ "$rc2" = 2 ] && grep -q "TOKENS_ACCOUNT_VAR" <<<"$out2" && ok "refuses an account setting that is not a variable name" || bad "account var: rc=$rc2 $out2"

# The seed's end date, with read_seed cut out of tofu.sh and Cloudflare stubbed.
{ cat <<'STUB'
set -euo pipefail
die() { echo "$1" >&2; exit "${2:-2}"; }
tty="$TTYF"; api=x; SEED_ID=
cf() { printf '{"success":true,"result":{"id":"s","expires_on":%s}}' "$END"; }
STUB
  grep '^seed_max_days=' "$TOFU"
  sed -n '/^read_seed() {/,/^}/p' "$TOFU"
  echo 'read_seed; echo accepted'
} > "$tmp/seed.sh"
printf 'made-up-seed\n' > "$tmp/tty"
seed_run() { rc=0; out=$(END="$1" TTYF="$tmp/tty" bash "$tmp/seed.sh" 2>&1) || rc=$?; }  # $1 = a JSON end date
ahead() { python3 -c 'import datetime as d,sys;print((d.datetime.now(d.timezone.utc)+d.timedelta(hours=int(sys.argv[1]))).strftime("\"%Y-%m-%dT%H:%M:%SZ\""))' "$1"; }

seed_run "$(ahead 44)"
[ "$rc" = 0 ] && grep -q accepted <<<"$out" && ok "takes a seed that ends tomorrow" || bad "seed tomorrow: rc=$rc $out"
seed_run "$(ahead 191)"
[ "$rc" = 0 ] && grep -q accepted <<<"$out" && ok "takes the week the dashboard offers, to the end of its last day" || bad "seed a week: rc=$rc $out"
seed_run "$(ahead 216)"
[ "$rc" = 2 ] && grep -q "at most 7 days out" <<<"$out" && ok "refuses a seed that lives nine days" || bad "seed 9 days: rc=$rc $out"
seed_run null
[ "$rc" = 2 ] && grep -q "never expires" <<<"$out" && ok "refuses a seed that never ends" || bad "seed never: rc=$rc $out"

echo "  $pass passed, $fail failed"
[ "$fail" = 0 ]
