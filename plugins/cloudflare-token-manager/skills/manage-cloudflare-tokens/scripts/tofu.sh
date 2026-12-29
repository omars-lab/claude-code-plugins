#!/usr/bin/env bash
# Run OpenTofu on a repo's Cloudflare tokens-as-code folder without leaking a secret.
# Shared by every repo (cloudflare-token-manager: manage-cloudflare-tokens); run it through the repo's make
# targets from tokens.mk, never by hand.
#
#   tofu.sh plan [--check]   what would change (uses the read token; Claude may run this)
#   tofu.sh apply            make the change (asks for a short-lived seed token; the person runs it)
#   tofu.sh rotate <key>     give one token a new value: user.<k>, account.<k> or r2.<k>
#   tofu.sh import           adopt the live user tokens .env already holds (once; uses the read token)
#   tofu.sh passphrase       make TOFU_STATE_PASSPHRASE in .env if it is missing (once)
#
# Settings (tokens.mk passes them; nothing here is about one repo or one account):
#   TOKENS_ENV_FILE     the .env new values go into (absolute; must be called .env and be gitignored)
#   TOKENS_TF_DIR       the repo's token folder (absolute), holding tokens.tf (a locals block only)
#   TOKENS_STATE_ITEM   the LastPass secure note the encrypted state is backed up to
#   TOKENS_ACCOUNT_VAR  the .env variable holding the account id      (default CF_ACCOUNT_ID)
#   TOKENS_READ_VAR     the .env variable holding the read token      (default CF_READ_TOKEN)
#   TOKENS_AFTER_SAVE   optional: a command run (clean environment, repo root) after new values are
#                       saved, e.g. to copy them to other repos. A failure is reported, not fatal.
#
# How no secret leaks, point by point:
#   - every secret reaches Docker by NAME (-e NAME), never as a value on a command line (ps);
#   - the seed is read at a hidden prompt from the terminal, never from a file or an argument;
#   - curl gets its Authorization header on stdin (-H @-), not as an argument;
#   - TF_LOG is forced empty, so no debug log (which can print values) is ever written;
#   - the state and plan files are encrypted by OpenTofu itself (versions.tf, enforced);
#   - a new token value goes from `tofu output` straight into dotenvx on stdin
#     (lib/dotenvx-set-stdin.js); nothing prints it.
# Exit 0 done, 1 a step failed, 2 cannot run (named fix).
set -euo pipefail

skill="$(cd "$(dirname "$0")/.." && pwd)"
lib="$skill/scripts/lib"
# Pinned here, never taken from the environment (dotenvx run puts .env there too): the image
# receives the seed, the state passphrase and every token value.
image="ghcr.io/opentofu/opentofu:1.13.11"
api="https://api.cloudflare.com/client/v4"
# A seed may live a week, which is what the dashboard offers;
# a one-day limit lasted a few hours). Whole days left, rounded down.
# It is still offered for deletion at the end of every run (the EXIT trap below) and flagged by the
# monthly audit while it lives.
seed_max_days=7
tty=/dev/tty
# Tests set TOFU_TTY to a path that does not exist, to check the no-terminal stop. It is used ONLY
# by need_tty, so it can make a run stop, never feed the seed prompt from a file.
no_tty_probe="${TOFU_TTY:-/dev/tty}"
account_var="${TOKENS_ACCOUNT_VAR:-CF_ACCOUNT_ID}"
read_var="${TOKENS_READ_VAR:-CF_READ_TOKEN}"

log() { printf '%s pid=%s ev=%s %s\n' "$(date -u +%FT%TZ)" "$$" "$1" "${2:-}" >&2; }
SEED_ID=""
die() {
  echo "✗ $1" >&2
  # A failure after the seed was typed still offers to delete it: it is a master key.
  if [ -n "$SEED_ID" ]; then local id="$SEED_ID"; SEED_ID=""; offer_seed_delete_id "$id"; fi
  log stop "code=${2:-2}"; exit "${2:-2}"
}

# Whatever way the run ends (Ctrl-C, a `set -e` stop inside a command substitution, a normal exit),
# offer to delete a seed that is still live, and keep the state files owner-only (OpenTofu writes
# them from Docker with its own permissions).
on_exit() {
  local rc=$?
  if [ -n "$SEED_ID" ]; then local id="$SEED_ID"; SEED_ID=""; offer_seed_delete_id "$id" || true; fi
  [ -z "${dir:-}" ] || chmod 600 "$dir"/terraform.tfstate* "$dir"/tokens.tfplan 2>/dev/null || true
  return $rc
}
trap on_exit EXIT
trap 'exit 130' INT TERM

need() { [ -n "${!1:-}" ] || die "$1 is not set in .env. ${2:-}"; }

[[ "$account_var" =~ ^[A-Z][A-Z0-9_]*$ ]] || die "TOKENS_ACCOUNT_VAR must be an env variable name."
[[ "$read_var" =~ ^[A-Z][A-Z0-9_]*$ ]] || die "TOKENS_READ_VAR must be an env variable name."

# The env file new values go into: make passes TOKENS_ENV_FILE, taken only from its command line.
env_file="${TOKENS_ENV_FILE:-}"
[ -n "$env_file" ] || die "Run this through make (make tokens-plan / tokens-apply)."
[ "$(basename "$env_file")" = ".env" ] || die "ENV_FILE must name a file called .env (got $env_file)."
[ -f "$env_file" ] || die "$env_file does not exist."
git -C "$(dirname "$env_file")" check-ignore -q "$env_file" 2>/dev/null \
  || die "$env_file is not gitignored where it sits, so a value saved there could be committed."

dir="${TOKENS_TF_DIR:-}"
[ -n "$dir" ] && [ -f "$dir/tokens.tf" ] || die "TOKENS_TF_DIR must name the folder holding the repo's tokens.tf (set TOKENS_DIR before including tokens.mk)."
repo="$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null)" || die "$dir is not inside a git repo."

# The shared core and provider pin are copied in before every run, so every repo runs the same
# resources at the same addresses. The repo git-ignores the copies; its tokens.tf holds only locals.
install_core() {
  grep -qE '^[[:space:]]*(resource|data|output|provider|terraform)[[:space:]]' "$dir/tokens.tf" \
    && die "$dir/tokens.tf must hold only a locals block: the resources, outputs and provider now come from the shared core (see the skill's SKILL.md, \"Moving a repo onto the shared core\")."
  for f in "$dir"/*.tf; do
    case "$(basename "$f")" in tokens.tf|zz-managed-*.tf) ;; *) die "$dir holds $(basename "$f"): only tokens.tf belongs there (the core supplies the rest)." ;; esac
  done
  git -C "$dir" check-ignore -q "$dir/zz-managed-core.tf" \
    || die "Add zz-managed-*.tf to $dir/.gitignore (the shared core is copied in on each run, never committed)."
  cp "$skill/tf/core.tf" "$dir/zz-managed-core.tf"
  cp "$skill/tf/versions.tf" "$dir/zz-managed-versions.tf"
}

# One OpenTofu run in Docker. Secrets go in by name only; the caller exports them first.
tofu() {
  docker run --rm -i \
    -u "$(id -u):$(id -g)" \
    -v "$dir:/w" -w /w \
    -e HOME=/w/.home \
    -e TF_LOG= -e TF_IN_AUTOMATION=1 -e TF_INPUT=0 \
    -e TF_VAR_state_passphrase -e TF_VAR_account_id -e TF_VAR_user_id -e CLOUDFLARE_API_TOKEN \
    "$image" "$@"
}

# curl with "Authorization: Bearer <token>" read from stdin, never from argv. $1 = token var name.
cf() {
  local var="$1"; shift
  printf 'Authorization: Bearer %s\n' "${!var}" | curl -sS --max-time 20 -H @- "$@"
}

# "<node> <dotenvx package dir>" for the dotenvx on PATH, so values reach its library on stdin.
locate_dotenvx() {
  local dx; dx=$(command -v dotenvx) || die "dotenvx not on PATH (npm i -g @dotenvx/dotenvx)."
  python3 - "$dx" <<'PY'
import json, os, sys
p = os.path.realpath(sys.argv[1])
while p != "/":
    p = os.path.dirname(p); j = os.path.join(p, "package.json")
    if os.path.isfile(j) and json.load(open(j)).get("name") == "@dotenvx/dotenvx":
        prefix = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(p))))
        node = os.path.join(prefix, "bin", "node")
        print(node if os.path.isfile(node) else "node", p); sys.exit(0)
sys.exit(1)
PY
}

setup() {
  need TOFU_STATE_PASSPHRASE "Run: make tokens-passphrase (once)."
  need "$account_var" "It holds the Cloudflare account id (not secret)."
  if [ -z "${CF_USER_ID:-}" ]; then
    # Not secret: the user id in any token row's user-level policy. Read once with the read token,
    # or with the seed when there is no read token yet (first set-up: apply reads the seed before
    # setup); either may list the rows, neither may call /user. Kept in .env, like the account id.
    lister="$read_var"; [ -n "${!read_var:-}" ] || lister=SEED
    [ -n "${!lister:-}" ] || die "$read_var is not set: run make tokens-apply (it uses the seed to start)."
    # `|| CF_USER_ID=` so a curl or JSON failure reaches the die below instead of a silent set -e exit.
    CF_USER_ID=$(cf "$lister" "$api/user/tokens?per_page=50" | python3 -c '
import json,sys
d=json.load(sys.stdin)
ids={k.rsplit(".",1)[1] for r in d.get("result") or [] for p in r.get("policies",[]) for k in p.get("resources",{}) if k.startswith("com.cloudflare.api.user.")}
print(ids.pop() if len(ids)==1 else "")' 2>/dev/null) || CF_USER_ID=
    [ -n "$CF_USER_ID" ] || die "Could not work out your Cloudflare user id from the token list."
    dotenvx set CF_USER_ID "$CF_USER_ID" -f "$env_file" -fk "$(dirname "$env_file")/.env.keys" >/dev/null \
      || die "Could not save CF_USER_ID in $env_file." 1
    echo "✓ CF_USER_ID saved in .env (not secret)" >&2
  fi
  export TF_VAR_state_passphrase="$TOFU_STATE_PASSPHRASE" TF_VAR_account_id="${!account_var}" TF_VAR_user_id="$CF_USER_ID"
  install_core
  sync_state
  log init_start
  tofu init -input=false -no-color >/dev/null || die "tofu init failed (network, or the provider version)." 1
  log init_done
}

# The seed is typed at a hidden prompt, so apply and rotate need a real terminal; checked FIRST,
# before Docker or the network, so a run with no one at the keyboard stops at once.
need_tty() {
  ( : <"$no_tty_probe" ) 2>/dev/null && ( : <"$tty" ) 2>/dev/null || die "No terminal: run this in your own terminal; it asks for the seed at a hidden prompt."
}

read_seed() {
  echo "Seed token: dashboard → My Profile → API Tokens → Create Token → template" >&2
  echo "\"Create Additional Tokens\", end date at most $seed_max_days days out. Paste it below (nothing shows)." >&2
  IFS= read -rs -p "Seed token: " SEED <"$tty"; echo >&2
  [ -n "$SEED" ] || die "No seed token given."
  local v; v=$(cf SEED "$api/user/tokens/verify") || die "Could not reach Cloudflare to check the seed." 1
  SEED_ID=$(python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["result"]["id"] if d.get("success") else "")' <<<"$v")
  [ -n "$SEED_ID" ] || die "The seed token does not work."
  local days; days=$(python3 -c '
import json,sys,datetime as dt
e=json.load(sys.stdin)["result"].get("expires_on")
print("none" if not e else (dt.datetime.fromisoformat(e.replace("Z","+00:00"))-dt.datetime.now(dt.timezone.utc)).days)' <<<"$v")
  [ "$days" != none ] || die "The seed token never expires. Make a new one that ends within $seed_max_days days, and delete this one."
  [ "$days" -le "$seed_max_days" ] || die "The seed token lives $days more days. Edit its end date on the dashboard to at most $seed_max_days days out, then run this again."
  export CLOUDFLARE_API_TOKEN="$SEED"
}

# LastPass copy of the encrypted state, through the shared lastpass-file.sh.
state_lpass() {
  LPASS_ITEM="$TOKENS_STATE_ITEM" LPASS_FILE="$dir/terraform.tfstate" LPASS_SANITY='"encrypted_data"' \
    bash "$skill/scripts/lastpass-file.sh" "$1"
}

# The state is not in git: it lives here and in LastPass. Before every run the two are made the
# same, so this checkout and the backup can never quietly drift apart:
#   identical -> go on;  one side missing -> copy it from the other;
#   same lineage, different serial -> the higher serial wins (a replaced local copy is kept as
#     terraform.tfstate.before-restore);
#   different lineage, or same serial with different bytes -> stop and ask (never guess).
# apply, rotate and import refuse to run without a LastPass login (they would change the state
# with no backup); plan only warns.
sync_state() {
  local f="$dir/terraform.tfstate" item="${TOKENS_STATE_ITEM:-}" remote verdict
  [ -n "$item" ] || die "Set TOKENS_STATE_ITEM (the LastPass note for the state) before including tokens.mk."
  if ! lpass status >/dev/null 2>&1; then
    case "${cmd:-}" in
      plan) echo "! Not logged in to LastPass: planning from this checkout's state without checking the backup." >&2
            [ -f "$f" ] || die "No token state here and no LastPass login: lpass login <email>, then make tokens-state-pull."
            return 0 ;;
      *) die "Log in to LastPass first (lpass login <email>): this run changes the token state and must back it up." ;;
    esac
  fi
  remote=$(mktemp); chmod 600 "$remote"
  lpass show --notes "$item" >"$remote" 2>/dev/null || : >"$remote"
  verdict=$(python3 "$lib/tofu_state_verdict.py" "$f" "$remote")
  rm -f "$remote"
  log state_sync "verdict=$verdict"
  case "$verdict" in
    same) ;;
    none) case "${cmd:-}" in import|apply) ;; *) die "No token state here or in LastPass. Start with make tokens-apply (new tokens) or make tokens-import (adopt existing ones)." ;; esac ;;
    pull) echo "↓ The LastPass copy of the token state is newer (or this checkout has none): pulling it." >&2
          state_lpass restore >&2 || die "Could not pull the token state from LastPass." 1 ;;
    push) echo "↑ This checkout's token state is newer than LastPass (or LastPass has none): pushing it." >&2
          state_lpass backup >&2 || die "Could not push the token state to LastPass." 1 ;;
    lineage) die "This checkout's token state and the LastPass copy are two different states (lineage differs). Decide which is right; to start over from Cloudflare, move the local one aside and run make tokens-import." ;;
    conflict) die "This checkout's token state and the LastPass copy have the same serial but differ. Compare them by hand before going on (make tokens-state-pull keeps the local one as .before-restore)." ;;
    *) die "Could not read the token state here or in LastPass (not JSON)." ;;
  esac
}

# After any change the state is backed up to LastPass (it is not in git). Not logged in: say so
# loudly, never fail the run, since the tokens already changed.
push_state() {
  if lpass status >/dev/null 2>&1; then
    state_lpass backup || echo "✗ The state was not backed up: run make tokens-state-push." >&2
  else
    echo "✗ Not logged in to LastPass, so the new state is NOT backed up yet. Run: lpass login <email>, then make tokens-state-push." >&2
  fi
}

offer_seed_delete() { [ -n "$SEED_ID" ] || return 0; local id="$SEED_ID"; SEED_ID=""; offer_seed_delete_id "$id"; }
offer_seed_delete_id() {
  local SEED_ID="$1" a; IFS= read -r -p "Delete the seed token now? It is not needed any more. [Y/n] " a <"$tty" || a=y
  case "$a" in [nN]*) echo "The seed stays until its end date; delete it on the dashboard when done." >&2 ;;
    *) if cf SEED -X DELETE "$api/user/tokens/$SEED_ID" | grep -q '"success":true'; then echo "✓ seed token deleted" >&2
       else echo "✗ could not delete the seed token; delete it on the dashboard" >&2; fi ;;
  esac
}

# After an apply: save every value that is new (made or rotated) into .env, on stdin only.
# Returns non-zero (never exits) so the caller still offers to delete the seed.
save_values() {
  local names; names=$(tofu output -json env_names) || { echo "✗ could not read the token names from the state" >&2; return 1; }
  # `tofu output -json values` holds every value; it goes through a pipe into python, which hands
  # each NEW one to the stdin helper and prints only names. dotenvx_loc is found before the apply.
  tofu output -json values | NAMES="$names" ENV_FILE="$env_file" LOC="$dotenvx_loc" \
    HELPER="$lib/dotenvx-set-stdin.js" python3 -c '
import json, os, subprocess, sys
vals = json.load(sys.stdin); names = json.loads(os.environ["NAMES"])
node, pkg = os.environ["LOC"].split(" ", 1)
keys = os.path.join(os.path.dirname(os.environ["ENV_FILE"]), ".env.keys")
bad = 0
for k, v in vals.items():
    var = names.get(k)
    if not v or not var:
        continue                      # imported (no value known) or no variable named
    if os.environ.get(var) == v:
        continue                      # .env already holds it
    r = subprocess.run([node, os.environ["HELPER"], var, os.environ["ENV_FILE"], keys, pkg],
                       input=v, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if r.returncode == 0:
        print(f"✓ {var}: new value saved in .env")
    else:
        bad = 1
        print(f"✗ {var}: the save failed ({r.stderr.strip()[-200:]}). The value is still in the encrypted "
              "state: run make tokens-apply again (it saves every value that differs from .env; with nothing to change it "
              "only saves).")
sys.exit(bad)
'
}

# After a save: the repo's own follow-up (TOKENS_AFTER_SAVE), in a clean environment: this process
# holds the seed, the state passphrase and the old decrypted .env values, none of which it may see.
# Returns non-zero (never exits) so the caller still offers to delete the seed.
after_save() {
  [ -n "${TOKENS_AFTER_SAVE:-}" ] || return 0
  log after_save_start
  ( cd "$repo" && env -i PATH="$PATH" HOME="$HOME" ${TMPDIR:+TMPDIR="$TMPDIR"} bash -c "$TOKENS_AFTER_SAVE" ) \
    || { echo "✗ The follow-up step (TOKENS_AFTER_SAVE) failed (above); the new values are in .env. Run it again by hand once fixed." >&2; log after_save_done "rc=1"; return 1; }
  log after_save_done "rc=0"
}

plan_then_apply() {
  local extra=("$@")
  # Found BEFORE anything changes: once a rotation has deleted the old token, the new value must be
  # savable. (Under `set -u`, macOS's bash 3.2 calls an empty "${extra[@]}" unbound, hence the +.)
  dotenvx_loc=$(locate_dotenvx) \
    || { offer_seed_delete; die "Cannot find the dotenvx package behind $(command -v dotenvx || echo dotenvx); nothing changed." 2; }
  log plan_start
  # On a failure, still offer to delete the seed (a master key) before stopping.
  tofu plan -input=false -no-color -out=tokens.tfplan ${extra[@]+"${extra[@]}"} || { offer_seed_delete; die "tofu plan failed." 1; }
  local a; IFS= read -r -p "Apply this plan? [y/N] " a <"$tty" || a=n
  case "$a" in [yY]*) ;; *) rm -f "$dir/tokens.tfplan"; echo "Nothing changed." >&2; return 0 ;; esac
  log apply_start
  # A failed apply may still have made a token (e.g. a rotation that made the new one, then failed
  # to delete the old): save what the state holds, then say how to finish.
  tofu apply -input=false -no-color tokens.tfplan || { rm -f "$dir/tokens.tfplan"; save_values || true
    push_state; offer_seed_delete
    die "tofu apply failed. A token it did make is in the encrypted state: make tokens-apply again saves any value .env lacks." 1; }
  rm -f "$dir/tokens.tfplan"
  log apply_done
  # A failed save is reported (exit 1) once the seed has been offered for deletion.
  save_values || save_failed=1
  # The state is backed up BEFORE the follow-up, so a slow or hung follow-up can't leave it
  # un-backed-up.
  push_state
  if [ "$save_failed" = 0 ]; then after_save || after_failed=1; fi
  echo "Next: make tokens-audit; re-encrypt .env if your repo commits an encrypted copy." >&2
}

save_failed=0
after_failed=0
dotenvx_loc=""
cmd="${1:-}"; shift || true
case "$cmd" in
  passphrase)
    if [ -n "${TOFU_STATE_PASSPHRASE:-}" ]; then echo "TOFU_STATE_PASSPHRASE is already set." >&2; exit 0; fi
    # A new passphrase could never open the state that is already there (encrypted).
    [ ! -e "$dir/terraform.tfstate" ] || die "$dir/terraform.tfstate exists, so its passphrase does too: restore TOFU_STATE_PASSPHRASE from your encrypted .env backup rather than making a new one."
    loc=$(locate_dotenvx) || die "Cannot find the dotenvx package behind $(command -v dotenvx)." 1
    # 48 random bytes, made and saved inside one pipe; never shown.
    python3 -c 'import secrets;print(secrets.token_urlsafe(48),end="")' | {
      "${loc%% *}" "$lib/dotenvx-set-stdin.js" TOFU_STATE_PASSPHRASE "$env_file" \
        "$(dirname "$env_file")/.env.keys" "${loc#* }" 2>/dev/null
    } || die "Could not save TOFU_STATE_PASSPHRASE." 1
    echo "✓ TOFU_STATE_PASSPHRASE made and saved in .env. Back up .env.keys (the dotenvx key) in LastPass." >&2 ;;
  plan)
    check=0; [ "${1:-}" = --check ] && { check=1; shift; }
    setup; need "$read_var" "Make it with make tokens-apply first."
    export CLOUDFLARE_API_TOKEN="${!read_var}"
    rc=0; tofu plan -input=false -no-color -lock=false -detailed-exitcode "$@" || rc=$?
    # -detailed-exitcode: 0 nothing to change, 2 changes planned, 1 error.
    # Anything else (1, or Docker's own 125/137) is a failure, never a pass.
    [ "$rc" = 0 ] || [ "$rc" = 2 ] || die "tofu plan failed (exit $rc)." 1
    if [ "$rc" = 2 ] && [ "$check" = 1 ]; then
      echo "✗ The live tokens differ from $dir/tokens.tf (above). In your own terminal: make tokens-apply." >&2
      exit 1
    fi
    exit 0 ;;
  apply)
    need_tty; SEED=; read_seed; setup; export CLOUDFLARE_API_TOKEN="$SEED"; plan_then_apply; offer_seed_delete
    [ "$save_failed" = 0 ] || die "A new value was not saved in .env (above)." 1
    [ "$after_failed" = 0 ] || die "The new values are in .env but the follow-up step failed (above)." 1 ;;
  rotate)
    key="${1:-}"; [[ "$key" =~ ^(user|account|r2)\.[a-z0-9_]+$ ]] || die "Say which token: make tokens-rotate TOKEN=user.<key> (or account.<key>, r2.<key>; see tokens.tf)."
    kind="${key%%.*}"; name="${key#*.}"
    case "$kind" in
      user) addr="cloudflare_api_token.user[\"$name\"]" ;;
      account) addr="cloudflare_account_token.account[\"$name\"]" ;;
      r2) addr="cloudflare_api_token.r2[\"$name\"]" ;;
    esac
    need_tty; SEED=; read_seed; setup; export CLOUDFLARE_API_TOKEN="$SEED"
    tofu state list 2>/dev/null | grep -qxF "$addr" || die "No token $key in the state (see tokens.tf): nothing to rotate."
    plan_then_apply -replace="$addr"; offer_seed_delete
    [ "$save_failed" = 0 ] || die "The new value was not saved in .env (above)." 1
    [ "$after_failed" = 0 ] || die "The new value is in .env but the follow-up step failed (above)." 1
    ;;
  import)
    setup; need "$read_var"
    export CLOUDFLARE_API_TOKEN="${!read_var}"
    seen=" "   # token ids already taken by an earlier key: one Cloudflare token may back one key only
    # The user tokens tokens.tf declares, as "key<TAB>env<TAB>row name" lines (names only).
    while IFS=$'\t' read -r k var want; do
      [ -n "$k" ] || continue
      [ -n "${!var:-}" ] || { echo "skip user.$k: $var is empty" >&2; continue; }
      id=$(cf "$var" "$api/user/tokens/verify" | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["result"]["id"] if d.get("success") else "")' 2>/dev/null) || id=
      [ -n "$id" ] || { echo "✗ user.$k: $var does not verify; it will be made new on apply" >&2; continue; }
      case "$seen" in *" $id "*)
        echo "✗ user.$k: $var holds the same token as an earlier one; not adopted, so apply makes it a row of its own" >&2
        continue ;;
      esac
      seen="$seen$id "
      if tofu state list 2>/dev/null | grep -qx "cloudflare_api_token.user\[\"$k\"\]"; then echo "= user.$k already adopted" >&2; continue; fi
      # Adopt only the row tokens.tf names for this key: a value copied from another place must not
      # become user.<key>.
      have=$(cf "$read_var" "$api/user/tokens/$id" | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["result"]["name"] if d.get("success") else "")' 2>/dev/null) || have=
      [ -n "$have" ] || die "Could not read the name of the row $var holds (the read token or the network): nothing more adopted; run make tokens-import again." 1
      if [ "$have" != "$want" ]; then
        echo "✗ user.$k: $var holds the row \"$have\", not \"$want\" (tokens.tf); not adopted, so apply makes the right one" >&2
        continue
      fi
      log import_start "key=user.$k"
      tofu import -input=false -no-color "cloudflare_api_token.user[\"$k\"]" "$id" >/dev/null || die "import of user.$k failed." 1
      echo "✓ user.$k adopted (its value stays in .env; the state has none until it is rotated)" >&2
    done < <(python3 -c '
import sys; sys.path.insert(0, sys.argv[1]); import tokens_file
for k, t in tokens_file.read(sys.argv[2])["user"].items():
    print(k, t["env"], t["name"], sep="\t")' "$lib" "$dir/tokens.tf")
    push_state ;;
  *) die "usage: tofu.sh plan|apply|rotate <key>|import|passphrase" ;;
esac
