#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# reference.sh UPSTREAM OUT [RUNS]
#
# Builds upstream's own compiler for x86-64 from its source, builds the common set with it, and runs that.
# UPSTREAM is a clean checkout of https://github.com/anthropics/rattle at the commit that manifest.json names.
# This is the first half of upstream's bootstrap.sh: AnTT builds the compiler that has no prover and no optimizer,
# which is all that an unproved baseline build needs. It takes three hours or so, and about 4 GiB for each job.
set -euo pipefail

[[ $# == 2 || $# == 3 ]] || { echo 'usage: reference.sh UPSTREAM OUT [RUNS]' >&2; exit 2; }
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { echo 'the reference is x86-64 Linux' >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd -P)
upstream=$(realpath "$1") out=$(realpath -m "$2") runs=${3:-5}
[[ ! -e $out ]] || { echo "output exists: $out" >&2; exit 2; }
[[ -z $(git -C "$upstream" status --porcelain) ]] || { echo "$upstream has local changes" >&2; exit 2; }
mkdir -p "$out"

(
  cd "$upstream/rattle"
  source bootstrap/steps.sh
  mkdir -p build/stage1
  export ANTT_CACHE_DIR=$PWD/build/stage1/antt-cache
  build_antt
  generate_sources
  bootstrap/mounts/generate.sh
  compile_with_antt build/stage1/bootstrap
  require_plain_files build/stage1/bootstrap
  cp build/stage1/bootstrap "$out/compiler"
)
sha256sum "$out/compiler"

python3 -B "$here/corpus.py" build "$out/compiler" "$upstream/rattle" "$out/built"
python3 -B "$here/corpus.py" run "$out/built/bin" "$out/result.json" --runs "$runs" --cases "$out/built/cases.json"
