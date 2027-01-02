#!/bin/bash
set -euo pipefail
[[ $# == 1 ]] || { echo "Usage: $0 /path/to/proof-gap-lab" >&2; exit 2; }
rev=5fda5911529aeb8cef4c9203287e218d2725aa20
work=$(mktemp -d)
echo "Scratch files and logs in $work"
git -C "$1" archive "$rev" rattle/generated/compiled/{baseline,compiler_ceil}/{src,proofs} \
    rattle/generated/reference/{baseline,compiler_ceil}/{src,specs} | tar -xf - -C "$work"

for name in baseline compiler_ceil; do
    mkdir "$work/$name"
    cd "$work/$name"
    for kind in compiled reference; do
        mv "$work/rattle/generated/$kind/$name" "$kind"
        file=$kind/src/lib.rt
        grep -Fxq '#![targets("x86_64-linux")]' "$file"
        sed -i '' 's/^#!\[targets("x86_64-linux")\]$/#![targets("x86_64-linux", "aarch64-linux")]/' "$file"
    done
    printf 'reference_%s reference/src/lib.rt\ncompiled_%s compiled/src/lib.rt reference_%s\n' \
        "$name" "$name" "$name" >lab.crates
done

cd "$work/baseline"
rattle-mac lab.crates --prove --library >case.log 2>&1 || { cat case.log >&2; exit 1; }
grep -Fx 'Checked compiled_baseline and the crates below it. No program or verdict.' case.log

cd "$work/compiler_ceil"
rc=0
rattle-mac lab.crates --prove --library >case.log 2>&1 || rc=$?
if [[ $rc == 1 ]] &&
    grep -Fq 'error: `transfer` has goals that its tactic' case.log &&
    grep -Fq 'goal returns, line 18 : ⟦result ≡ reference src dst amount⟧' case.log &&
    grep -Fq 'Rattle.compiled_compiler_ceil.crate.needs use transfer-returns-goal' case.log &&
    grep -Fxq 'found 1 error' case.log &&
    grep -Fxq 'rattle-mac: theorem failed with status 1' case.log; then
    echo 'compiler_ceil failed the expected transfer return goal.'
else
    cat case.log >&2
    echo "Unexpected compiler_ceil result (exit $rc)" >&2
    exit 1
fi
