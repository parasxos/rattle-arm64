#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run from a fresh release archive. The caller supplies absolute KIT and OUT paths.
set -euo pipefail
: "${KIT:?set KIT to the 0.4.2 libexec directory}" "${OUT:?set OUT to an empty directory}"
test "$(cat "$KIT/SOURCE")" = 5682cfff3f6e0c4182c35f7bc048be98712c1c17
backend=rattle/compiler/backend/aarch64
proofs=$backend/proofs
upstream=rattle/compiler/backend/codegen
export ANTT_CORE="$KIT/bin/antt-core"

# The same text comparisons as the statements_test targets. The first takes
# Quick's Refused file with the substitutions from flat_tests/BUILD.bazel.
mkdir -p "$OUT/cut/specs"
sed -e '/x86_processor\.specs\.Instruction use/d' \
    -e 's/Cpu Registers/Cpu it.x86.chip.Registers/g' \
    -e 's/MayRun it\.x86\.machine/it.x86.chip.MayRun/g' \
    -e 's/Step it\.x86\.machine/it.x86.chip.Step/g' \
    "$upstream/quick/tests/specs/Refused.antt" > "$OUT/cut/specs/Refused.antt"
sh "$proofs/flat_tests/statements.sh" "$upstream/quick/tests/specs/Accepted.antt" \
    "$upstream"/quick/tests/lemmas/*.antt "$OUT/cut/specs/Refused.antt" "$proofs"/flat_tests/arm64/lemmas/*.antt
sh "$proofs/o3_emission_tests/statements.sh" \
    "$proofs"/o3_emission_tests/lemmas/{Unrelated,Inhabited,Refused,Right,Relay}.antt \
    "$upstream"/optimizing/emission/tests/lemmas/*.antt
sh "$proofs/o3_refinement_tests/statements.sh" "$upstream"/common/refinement/tests/lemmas/*.antt \
    "$upstream"/common/refinement/tests/lemmas/Written/*.antt "$proofs"/o3_refinement_tests/arm64/lemmas/*.antt
echo 'Three statement comparisons passed'
if [ "${1-}" = statements ]; then exit 0; fi

for file in "$backend"/{manifest_test,proofs/fingerprints/test_fingerprint,proofs/mutations/test_reuse}.py \
            macos/bootstrap/{test_bootstrap,test_cache}.py macos/from-antt/test_stage1.py; do
    python3 -B "$file" -v
done
python3 -B "$backend/macos/test-runtime.py"
python3 -B macos/bootstrap/test_jobs.py "$KIT"
python3 -B macos/bootstrap/build.py "$KIT" rattle/tools/float-constants/src/main.rt -o "$OUT/float_constants"
bash rattle/tools/float-constants/tests/listed_test.sh "$OUT/float_constants" rattle/library/core/src/num/elementary

rustc --edition 2024 --test -O -Cllvm-args=-opt-disable=ipsccp,argpromotion -Cllvm-args=-opt-bisect-verbose=false \
    rattle/bootstrap/image/memory.rs -o "$OUT/memory"
"$OUT/memory"
python3 -B "$(dirname "$0")/allocator.py" "$PWD"
(cd antt && cargo test --locked -j 1 --lib -p antt-appendvec -p antt-terms)
python3 -B arm64-evidence/dr/fixtures/fixtures.py "$ANTT_CORE" antt/fixtures \
    --kernels new --jobs 2 -o "$OUT/antt.tsv"
cut -f1-3 arm64-evidence/dr/fixtures/results.tsv | cmp - "$OUT/antt.tsv"
