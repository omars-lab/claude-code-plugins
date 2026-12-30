#!/usr/bin/env bash
# lastpass-file.sh: keep one file in LastPass as a secure note (the lpass CLI can't upload
# attachments), and get it back. Shared by every repo (cloudflare-token-manager: manage-cloudflare-tokens);
# tofu.sh and the tokens-state-* targets use it for OpenTofu's encrypted state. A repo can use it
# for its dotenvx key (.env.keys) too.
#
# Settings (all required; nothing here is about one repo):
#   LPASS_ITEM    the LastPass item, e.g. dotenvx\<group>/<repo>/tofu-tokens-state
#   LPASS_FILE    the file to back up or restore
#   LPASS_SANITY  optional grep -E pattern a good restore must contain (default: any content)
#
# Usage: lastpass-file.sh backup|restore|status
# Requires: lpass CLI (brew install lastpass-cli) and a session (lpass login <email>).
# It NEVER prints the file; it pipes it between the file and lpass.
set -uo pipefail

ITEM="${LPASS_ITEM:-}"
KEYFILE="${LPASS_FILE:-}"
SANITY="${LPASS_SANITY:-.}"
[ -n "$ITEM" ] && [ -n "$KEYFILE" ] || { printf '  [FAIL] set LPASS_ITEM and LPASS_FILE\n' >&2; exit 2; }

die() { printf '  [FAIL] %s\n' "$1" >&2; exit 1; }

need_lpass() {
  command -v lpass >/dev/null 2>&1 || die "lpass CLI not installed — brew install lastpass-cli"
  if ! lpass status >/dev/null 2>&1; then
    die "not logged in to LastPass — run:  lpass login <your-email>   (interactive; MFA if enabled)"
  fi
}

case "${1:-}" in
  backup)
    need_lpass
    [ -f "$KEYFILE" ] || die "$KEYFILE not found — nothing to back up "
    # A LastPass secure note holds about 45,000 characters (the lpass CLI can't upload attachments,
    # so a file goes in as a note). Refuse a file that would be cut short rather than store half.
    size=$(wc -c < "$KEYFILE" | tr -d ' ')
    [ "$size" -le 40000 ] || die "$KEYFILE is $size bytes; a LastPass note holds about 45,000. Split it or upload it as an attachment in the web vault."
    # Upsert: if the item exists, edit it; else create it. Content = the raw file.
    if lpass show "$ITEM" >/dev/null 2>&1; then
      # `lpass edit --non-interactive --notes` reads the note body from stdin.
      lpass edit --non-interactive --notes "$ITEM" < "$KEYFILE" \
        && printf '  [OK] updated LastPass item "%s" from %s\n' "$ITEM" "$KEYFILE" \
        || die "lpass edit failed"
    else
      # Create a secure note. With --notes, `lpass add --non-interactive` takes stdin as the note body
      # as is. (It used to be fed "Notes: <body>", which stored that prefix and a newline in the
      # note: a restored file then began with "Notes: ". Found 2026-12-14 by the read-back below.)
      lpass add --non-interactive --notes "$ITEM" < "$KEYFILE" \
        && printf '  [OK] created LastPass item "%s" from %s\n' "$ITEM" "$KEYFILE" \
        || die "lpass add failed"
    fi
    # lpass writes go to a local cache; force a sync so a subsequent `key-status`/`show` sees it.
    lpass sync >/dev/null 2>&1 || true
    # Read it back and compare byte for byte: a backup that does not restore as the same file is
    # not a backup. Nothing is printed; the copy goes to a private temp file and is removed.
    back=$(mktemp); chmod 600 "$back"
    lpass show --notes "$ITEM" > "$back" 2>/dev/null
    # `lpass show` ends a note with one newline of its own, so trailing newlines are ignored;
    # every other byte must match.
    if python3 -c 'import sys;a,b=(open(f,"rb").read().rstrip(b"\n") for f in sys.argv[1:3]);sys.exit(a!=b)' "$KEYFILE" "$back"; then
      rm -f "$back"; printf '  [OK] read back from LastPass: identical\n'
    else rm -f "$back"; die "LastPass item \"$ITEM\" does not read back the same as $KEYFILE. Do not rely on it; check the item."; fi
    ;;
  restore)
    need_lpass
    lpass show "$ITEM" >/dev/null 2>&1 || die "LastPass item \"$ITEM\" not found — was it backed up?"
    if [ -f "$KEYFILE" ]; then
      # Kept beside it (gitignored) so a pull never loses a newer local copy by accident.
      cp -p "$KEYFILE" "$KEYFILE.before-restore"
      printf '  [note] %s already exists; the old copy is kept as %s.before-restore\n' "$KEYFILE" "$KEYFILE" >&2
    fi
    # --notes prints just the note body (the file's content).
    lpass show --notes "$ITEM" > "$KEYFILE" || die "lpass show failed"
    chmod 600 "$KEYFILE"
    # sanity: must contain what a good copy holds
    if grep -qE "$SANITY" "$KEYFILE"; then
      printf '  [OK] restored %s from LastPass item "%s"\n' "$KEYFILE" "$ITEM"
    else
      die "restored file does not match '$SANITY' — check the LastPass item content"
    fi
    ;;
  status)
    command -v lpass >/dev/null 2>&1 || die "lpass CLI not installed"
    lpass status 2>&1 | sed 's/^/  lpass: /'
    if lpass status >/dev/null 2>&1; then
      if lpass show "$ITEM" >/dev/null 2>&1; then
        printf '  backup: item "%s" EXISTS in LastPass\n' "$ITEM"
      else
        printf '  backup: item "%s" NOT found — back it up first\n' "$ITEM"
      fi
    fi
    [ -f "$KEYFILE" ] && printf '  local: %s present\n' "$KEYFILE" || printf '  local: %s MISSING — restore it\n' "$KEYFILE"
    ;;
  *)
    echo "usage: lastpass-file.sh {backup|restore|status}" >&2; exit 2;;
esac
