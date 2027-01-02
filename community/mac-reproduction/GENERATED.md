# Generated sources for Mac 0.4.2

[generated-770aa00d2/](generated-770aa00d2/) preserves the five text files
from [Actions run 52089214322](https://github.com/parasxos/rattle-arm64/actions/runs/52089214322),
artifact `mac-inputs-770aa00d271383e63fdb1323cd566a56c395f8bb`.
Use this directory as the `bundle` input after the artifact expires.
The original bytes and notices are unchanged. See [LICENSE](../../LICENSE)
and [NOTICE](../../NOTICE).

`SOURCE` identifies the historical generator revision. `SHA256SUMS`
covers that file and three generated Rattle sources for the AArch64
table listings, compiler source hash and logic hashes. The
[0.4.2 recipe](0.4.2.json) pins the manifest itself. This supplies one
input to the [frozen build](REBUILD.md), with no compiler or proof archive.

To regenerate independently, use a checkout with the full history and the
[Linux ARM64 prerequisites](../../macos/rebuild/REGENERATE.md).
Run from the repository root.

```sh
set -eu
commit=770aa00d271383e63fdb1323cd566a56c395f8bb
generated="$(mktemp -d)/bundle"
CARGO_BUILD_JOBS=2 bash macos/rebuild/regenerate.sh prepare "$PWD" "$commit" "$generated"
(
  cd "$generated"
  echo 'a9ee8ed91a6ad64d4bfa53f94a1e9d451816ecefb46f0decf63a5c707a59e7f7  SHA256SUMS' | sha256sum -c
  sha256sum -c SHA256SUMS
)
```
