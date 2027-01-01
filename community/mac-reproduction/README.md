# Check the Mac 0.4.2 build inputs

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

For an actual rebuild, use a separate full, clean checkout of `v0.4.2`
on macOS 26 or newer. The recipe also relies on the local Python,
Apple build and signing tools, Darwin LLD and Rust binaries. Their exact
executable hashes remain unpinned. The checker cannot establish seed
provenance, rebuild the CLI or establish library or executable equality.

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
exact Xcode build or the SDK used by every later command. A separate
rebuild with fully pinned tools is still needed.
