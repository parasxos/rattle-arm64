#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Start with a trusted Maraca binary starter. Change only a throwaway copy.
set -euo pipefail
[[ $# == 1 ]] || { echo "usage: $0 PROJECT_DIRECTORY" >&2; exit 2; }
seed=$(CDPATH= cd -- "$1" && pwd -P)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$seed" "$work/control"

# The compiler includes the crate name in the test ID.
listing=$(rattle-mac test "$seed" --list |
    awk 'NF == 2 && $2 ~ /^[^:]+::test_checked_add$/')
if [[ -z $listing || $listing == *$'\n'* ]]; then
    echo "Expected one ordinary test named test_checked_add in the starter" >&2
    exit 2
fi
read -r id name <<< "$listing"
rattle-mac test "$seed" --filter "$id"
diff -qr "$seed" "$work/control"
cd "$work/control"
python3 -IB - <<'PY'
from pathlib import Path

path = Path("src/main.rt")
if path.parent.is_symlink() or path.is_symlink():
    raise SystemExit("Cannot edit a linked src or main.rt in the temporary copy")
seed = path.read_bytes()
expected = b"checked_add(i64::MAX, 1), None"
if seed.count(expected) != 1:
    raise SystemExit("Expected one starter overflow assertion in src/main.rt")
path.write_bytes(seed.replace(expected, b"checked_add(i64::MAX, 1), Some(0)"))
PY
status=0
rattle-mac test --filter "$id" > "$work/log" || status=$?
cat "$work/log"
if [[ $status != 1 ]] || ! grep -Fxq "FAILED  $name: panicked" "$work/log"; then
    echo "Expected $name to panic with the wrong answer, got exit code $status" >&2
    exit 1
fi
echo 'PASS: the original starter passed unchanged and the wrong expectation failed.'
