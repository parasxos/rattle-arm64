#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
export LC_ALL=C
[[ $(uname -s)-$(uname -m) == Linux-aarch64 ]] || { echo "AArch64 Linux required" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
backend=$(cd "$here/../../../../rattle/compiler/backend/aarch64" && pwd)
compiler=$(realpath "${RATTLE:?set RATTLE to a staged compiler}")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# The bootstrap's own functions read the dependencies from the BUILD files.
cd "$here/../../../../rattle"
source bootstrap/steps.sh
listings=compiler/backend/aarch64/tables/listings:table_listings
# The one generated crate. A bootstrapped tree has it; writing it needs antt on the PATH.
[ -f "$(root $listings)" ] || compiler/backend/aarch64/tables/generate.sh
sha256sum "$compiler"
objects=()
for crate in $(crates compiler/backend/aarch64/quick/encode:a64_encode); do
    for kind in interface codegen-interface object; do
        source_step "$compiler" "$work" "$crate" "$kind"
    done
    objects+=("$work/$(name "$crate").object")
done
options=()
for dependency in core os access global alloc heap std assembler object a64_encode; do
    options+=(--interface "$work/$dependency.interface" --codegen-interface "$work/$dependency.codegen-interface")
done
for kind in interface codegen-interface; do
    step "$compiler" "$work" probe "$kind" "${options[@]}" "$here/probe.rt"
done
step "$compiler" "$work" probe object "${options[@]}" --baseline "$here/probe.rt"
"$compiler" link --unproved --library-crates core,os,access,heap,global,alloc,std \
    --crate-name probe --output "$work/probe" "${objects[@]}" "$work/probe.object"
"$work/probe" | tee "$work/words"
# The first 8 lines are the recorded cases of result.txt; the rest are at sp.
diff -u "$here/expected" <(head -n 8 "$work/words")
diff -u "$here/expected-sp" <(tail -n +9 "$work/words")
echo "PASS OW28 Quick scalar emission, 8 cases, 44 instruction words, and 4 at sp"
