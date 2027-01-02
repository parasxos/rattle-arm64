#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run in a fresh ARM64 Linux directory containing main.rt, measure.py, summarize.py, check_input.py, build.sh, hook.rt and instrument.sh.
set -euo pipefail
export GIT_NO_LAZY_FETCH=1
: "${PORT:?Path to local parasxos/rattle-arm64 clone}"
: "${FOUNDATION:?Path to local rattle-foundation/rattle clone}"
: "${RATTLE:?Path to local ARM64 Linux Rattle compiler}"
[[ $(uname -sm) == 'Linux aarch64' ]]
case "${1:-}" in
    dec31) rev=3e22653e6810e6b75ae012f654f33dd083a10882 ;;
    v0.1.0) rev=df87be9e853fe0140a8286f93207a58004025fd7 ;;
    *) echo "Usage: bash reproduce.sh dec31|v0.1.0" >&2; exit 2 ;;
esac
[[ ! -e source && ! -e rattle && ! -e rss && ! -e results.csv && ! -e build.log ]]
mkdir source
git -C "$PORT" archive df8417eedc35ce2d97526083d147c26a0a85d595 rattle/library | tar xf -
git -C "$FOUNDATION" archive "$rev" rattle/library/heap/src rattle/library/third_party/mimalloc | tar xf - -C source
bash instrument.sh 2>&1 | tee build.log
python3 -B check_input.py "$1" | tee inputs.txt
timeout 90 python3 -B measure.py | tee results.csv
python3 -B summarize.py
