#!/usr/bin/env bash
# Contract tests for lib/tofu_state_verdict.py: which way the token state moves so this
# checkout and its LastPass backup never drift apart (tofu.sh sync_state). Offline.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
V="$(cd "$HERE/.." && pwd)/lib/tofu_state_verdict.py"
pass=0; fail=0
ok()  { printf '  \033[32m✓\033[0m %s\n' "$1"; pass=$((pass+1)); }
bad() { printf '  \033[31m✗\033[0m %s\n' "$1"; fail=$((fail+1)); }
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
st() { printf '{"serial":%s,"lineage":"%s","encrypted_data":"%s"}' "$1" "$2" "$3" > "$4"; }
check() { local want="$1" name="$2"; got=$(python3 "$V" "$t/local" "$t/remote"); [ "$got" = "$want" ] && ok "$name" || bad "$name: got $got, want $want"; rm -f "$t/local" "$t/remote"; }

echo "token state sync:"
st 3 L1 aaa "$t/local"; st 3 L1 aaa "$t/remote"; printf '\n' >> "$t/remote"
check same "identical (LastPass's extra trailing newline ignored)"
check none "neither side has a state"
st 3 L1 aaa "$t/remote"; check pull "only LastPass has one: pull"
st 3 L1 aaa "$t/local"; check push "only this checkout has one: push"
st 4 L1 bbb "$t/local"; st 3 L1 aaa "$t/remote"; check push "this checkout is newer: push"
st 3 L1 aaa "$t/local"; st 5 L1 ccc "$t/remote"; check pull "LastPass is newer: pull"
st 3 L1 aaa "$t/local"; st 9 L2 zzz "$t/remote"; check lineage "two different states: stop"
st 3 L1 aaa "$t/local"; st 3 L1 xxx "$t/remote"; check conflict "same serial, different bytes: stop"
st 3 L1 aaa "$t/local"; printf 'Notes: {"serial":3}' > "$t/remote"; check bad "a copy that is not JSON (the old Notes: bug): stop"
echo "  $pass passed, $fail failed"
[ "$fail" = 0 ]
