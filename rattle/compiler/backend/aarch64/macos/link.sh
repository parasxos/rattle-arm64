#!/bin/sh
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# link.sh IMAGE.s OUTPUT: on a Mac, makes the executable of what `--target aarch64-macos` wrote.
# No theorem covers this file.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
flags=$(sed -n 's|^// link:||p' "$1")
# PLANT=1 makes the shim lose the last byte of each write, for compare.sh.
# The new linker crashes as it writes the compact unwind table of this image.
xcrun clang -arch arm64 -O1 -Wall ${PLANT:+-DPLANT_WRITE} "$here/shim.c" "$here/gate.s" \
    -x assembler "$1" $flags -Wl,-no_compact_unwind -o "$2"
codesign --verify --strict "$2"
