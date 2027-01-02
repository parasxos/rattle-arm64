#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the one unwind-only case with rustc, as in Foundation stack/test.sh.
set -euo pipefail
out=$1
rustc -Vv
deps=()
for crate in http http2 runtime datetime; do
    rustc --edition 2024 --crate-type rlib --crate-name "$crate" "stack/$crate/src/lib.rs" -o "$out/lib$crate.rlib"
    deps+=(--extern "$crate=$out/lib$crate.rlib")
done
rustc --edition 2024 --test --crate-name server -L "$out" "${deps[@]}" stack/server/src/lib.rs -o "$out/server-rust"
"$out/server-rust" --list > "$out/rust-tests.txt"
python3 -B - "$out" <<'PYTHON'
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])
selected = json.loads((out / "inventory.json").read_text())
listed = set((out / "rust-tests.txt").read_text().splitlines())
missing = [row["name"] for row in selected if row["name"].removeprefix("server::") + ": test" not in listed]
if missing:
    raise SystemExit(f"rustc did not list selected tests: {missing}")
print(f"rustc listed all {len(selected)} selected tests")
PYTHON
