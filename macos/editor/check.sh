#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Run only in a local Mac login session with a trusted kit and checkout.
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd -P)
app='/Applications/Visual Studio Code.app'
code="$app/Contents/Resources/app/bin/code"
out=$(mktemp -d "${1:?pass an existing output directory}/editor.XXXXXX")
out=$(cd "$out" && pwd -P)
echo "$out"
mkdir "$out/blank"
archive=$(python3 -B "$here/package.py" "$out")
copy=$(python3 -B "$here/package.py" "$out/repeat")
cmp "$archive" "$copy"
shasum -a 256 "$archive"

# Keep both the CLI and the test host separate from existing windows.
unset VSCODE_IPC_HOOK_CLI
"$code" --user-data-dir="$out/profile" --extensions-dir="$out/extensions" \
    --install-extension "$archive"
# Trust only this empty, disposable workspace and the packaged example.
open -gjnWa "$app" --env "RATTLE_PROOF_CACHE=$out/proof-cache" --args \
    --user-data-dir="$out/profile" --extensions-dir="$out/extensions" \
    --disable-workspace-trust --skip-welcome --skip-release-notes \
    --disable-updates --disable-telemetry --disable-gpu --disable-experiments \
    --extensionDevelopmentPath="$here/test" --extensionTestsPath="$here/test/run.js" \
    "$out/blank"
cat "$out/host.log"
grep -qx PASS "$out/host.log"
