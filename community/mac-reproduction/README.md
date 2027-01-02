# Check the Mac 0.4.2 build inputs

[Recover all seven inputs](REBUILD.md#prepare-the-seven-inputs) from the
public 0.3.2 Mac kit, this repository and the locked Cargo dependencies.
Then [rebuild the commands and libraries](REBUILD.md#run-the-frozen-recipe)
in a private directory on Apple Silicon. The check compares a fresh build
with the fixed local recipe and reports differences from the published
kit separately. It leaves the installed Homebrew package alone.

Run this in a clone containing the release tag. The checker works from Git
objects, so your current branch can be ahead of the release.

```sh
python3 -IB community/mac-reproduction/check.py
```

[The manifest](0.4.2.json) identifies the compiler, Darwin runtime, AnTT,
Mac tools, x86 model, Cargo lock and [release recipe](https://github.com/parasxos/rattle-arm64/blob/5682cfff3f6e0c4182c35f7bc048be98712c1c17/macos/package/dev/build_release.py).
The command compares recorded identities. It neither downloads dependencies
nor executes the tagged Python file.

* Add `--inputs /path/to/inputs` to check the actual files. Under that
  directory put the seed kit as `kit`, generated sources as `bundle`,
  the AnTT archive and shims as `antt`, the vendored crates as `vendor`
  and dependency notices as `notices`. The two compilers are seeds, not
  the new release outputs. The bundle pin covers its SHA256SUMS file.
  Source materialisation and file validation still belong to the builder.
* Add `--host` on Apple Silicon to require the Xcode and SDK builds of the
  [January trial](../mac-comparison/pins.json) and the Rust tool versions
  required by the tagged [host build](https://github.com/parasxos/rattle-arm64/blob/5682cfff3f6e0c4182c35f7bc048be98712c1c17/macos/package/dev/host/compile.py).
  The trial specifies a candidate environment for another build.
  The release builder's Xcode and SDK identities remain unknown.

## Check the compiler tools before a rebuild

Run this from a trusted checkout with the recorded Python 3.15.2 on
Apple Silicon. It loads the local compiler builder to select its tools.
It stops if the two tool selection scripts differ from 0.4.2.

```sh
python3.15 -IB community/mac-reproduction/check.py --host --generation-tools
```

The two checks answer different questions. On 1 January 2027 the host
matched the trial with Xcode 27.3 and the 27.3 default SDK. The compiler
builder chose the Command Line Tools 26.5 SDK for its linker. All seven
[recorded fields](0.4.2-delivery.json) matched both compiler generations,
including the selected SDK settings and the linker binary by SHA256.

On that same Mac this control still passed the host check and failed
the compiler check at `sdk_sha256`.

```sh
SDKROOT="$(xcrun --show-sdk-path)" python3.15 -IB community/mac-reproduction/check.py --host --generation-tools
```

For an actual rebuild, use a separate full, clean checkout of `v0.4.2`
on macOS 26 or newer. Compare the [candidate tool binaries](TOOLCHAIN.md) in the same shell
you will use for the build.

```sh
python3.15 -IB community/mac-reproduction/toolchain.py
```

The Python, Rust and Apple tool hashes identify a candidate environment
on the trial Mac. We still lack the original build machine's full record.
Matching the tools alone cannot establish seed provenance or reproduce
the compiler and libraries.

## Compare the installed files to the release staging directory

From the repository root, use the original 0.4.2 Homebrew installation.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
python3 -IB community/mac-reproduction/delivery.py "$kit"
```

[The release record](0.4.2-delivery.json) contains 39 file hashes from
the original staging directory, the seven formula resource hashes, two
compiler generation records and the tools they reported. On 1 January
2027 the installed eight commands, 21 library files and ten top-level
host files matched. This check covers file contents. It does not cover
all nested files or the active proof cache.

With the release builder's saved artifacts, add
`--release OUT PROOFS FORMULA`. Use the output directory from
`build_release.py`, the separate proof archive and the pinned formula.
This checks all seven downloads, both compiler executables and their
generation records, the seed chain, and the same 39 files in
`OUT/prefix`. The output compiler of the first generation seeded the
second. The two compiler hashes differ. They came from consecutive
stages of one build.

To compare SDK settings, supply a directory as well.

```sh
python3 -IB community/mac-reproduction/delivery.py "$kit" \
  --sdk /Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk
```

The two generation records have the same `SDKSettings.json` digest.
The local 26.5 SDK matched. The default 27.3 SDK from `xcrun` failed
this check. [The Mach-O builder](../../macos/macho.py) can select a
Command Line Tools SDK for compatibility with the linker. The digest
covers the settings file alone. It cannot identify every header, the
exact Xcode build or the SDK used by every later command. The [rebuild
record](REBUILD.md) describes the tools used for a new build.

## Compare every installed file with the published archives

If Homebrew still has the seven downloads, run this from the checkout root.

```sh
python3 -IB community/mac-reproduction/installed.py "$(brew --prefix rattle-arm64)/libexec"
```

[The comparison](installed.py) reads the archives in the Homebrew cache.
It verifies the seven pinned hashes before opening them. It runs no kit
program, extracts no file into the installation and downloads nothing.
Use `--cache DIR` to point to a separate copy of the seven resources.

On 1 January 2027 all **8,239 regular files** matched. There were 581 in
the base kit, 4,443 in the host, 15 in the driver and 3,199 in the proof
archive. The remaining file is the proof archive checksum written during
installation. The inventory digest was
`7e5c7f24bdaa1e22f4133894744cabbe4f54b5b2677f6240287f27111519e82b`.

The comparison follows the formula's placement of the driver, host and
libraries. For the proof records it compares the decoded bytes and the
sorted manifest that the installer writes. It rejects a truncated stream
or extra bytes after a stream. The inventory hashes the compact sorted
JSON map from each installed relative path to its length and SHA256
after decoding.

This checks the delivered contents. It excludes file modes, the two
external tool links and Homebrew wrappers outside `libexec`. It does
not check the proofs again or establish that a second build from source
produces the same release.

The [Mac export replay](verdict/README.md#replay-the-releases-mac-exports) uses
the same frozen build to check the writer and four related compiler crates.

## Compare a second Mac with the M2 Max

The [first receipt](builder-m2-max-20270101.json) came from one M2 Max.
On another Mac, [prepare the inputs](REBUILD.md#prepare-the-seven-inputs)
and run the [frozen build](REBUILD.md#run-the-frozen-recipe) once.
Keep its output on that Mac. Run these commands from the repository root
with the same Python, Rust and Apple tools.

The commands fetch the 0.4.2 formula from the [pinned tap commit](../mac-comparison/pins.json)
and verify its SHA256 without installing it or requiring a local tap.
To work offline, replace the `curl` line with
`cp /path/to/rattle-arm64.rb "$dir/formula.rb"`. Run `shasum` in either case.

```sh
(
  set -e
  dir=$(mktemp -d)
  pins=community/mac-comparison/pins.json
  url=$(plutil -extract ours.formula raw "$pins")
  sha=$(plutil -extract ours.sha256 raw "$pins")
  curl -qfsS --proto '=https' "$url" -o "$dir/formula.rb"
  printf '%s  %s\n' "$sha" "$dir/formula.rb" | shasum -a 256 -c -

  export PATH="$(brew --prefix rust)/bin:$(brew --prefix python@3.15)/bin:$PATH"
  d=community/mac-reproduction
  python3.15 -IB "$d/builders.py" record /private/tmp/rattle-0.4.2-rebuild \
    "$dir/formula.rb" "$dir/second.json"
  echo "$dir/second.json"
  python3.15 -IB "$d/builders.py" compare "$d/builder-m2-max-20270101.json" "$dir/second.json"
)
```

[The reader](builders.py) ties the formula digest and all seven resource
pins to the distribution record. It records the six rebuilt resources
separately. The proof download is outside this build. It verifies the
six ad hoc signatures in the rebuilt kit, including the native file
checker in `share/rattle/host/rattle-mac-check`. It compares the command,
library and host files before Homebrew wraps them. The file inventory
covers names and contents, excluding timestamps. The published host
still differs because the earlier build used a different path.

On 2 January we read the saved 1 January build again on the same M2 Max.
All original fields matched. We added the architecture, the macOS
hypervisor flag and the GitHub Actions flag observed when recording it.
These describe the Mac running the recorder. Run it on the machine that
built the files. The receipt omits the computer name, serial number and
local paths. Nothing is uploaded. Only exchange records with permission.

The comparison rejects incomplete hardware information, virtual Macs,
GitHub Actions runs and duplicate receipts. If every output and all 20
stage times match, review the original logs. Two Macs can have the same
model. Different records alone cannot demonstrate separate physical
machines. Check with both operators which machine ran the full recipe
and whether they reused any build outputs.
