#!/bin/bash
set -euo pipefail
lib=source/rattle/library/heap/src/lib.rt
echo "40d9edc9d116ca3ccd74455209caf79d5df6e421520e34b341390d832bd3f5eb  $lib" | sha256sum -c -
sha256sum "$lib" source/rattle/library/heap/src/vacant.rt hook.rt
cat hook.rt >> "$lib"
sha256sum "$lib"
bash build.sh
