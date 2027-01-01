# Compare the Mac rebuild tools

[The 16 SHA256 digests](toolchain.json) describe one candidate for a
[0.4.2 build](https://github.com/parasxos/rattle-arm64/blob/5682cfff3f6e0c4182c35f7bc048be98712c1c17/macos/package/dev/build_release.py).
We measured them on Apple Silicon on 1 January 2027 with Homebrew Python
3.15.2, Homebrew Rust 1.100.1 and Xcode 27.3. We do not know which exact
binaries built the published release.

From the root of a trusted checkout, use the same Python and environment
you intend to use for the build.

```sh
python3.15 -IB community/mac-reproduction/toolchain.py
```

All 16 matched on the trial Mac. Add `--print` to see the local hashes
without comparing them. The record covers these files.

* Python's launcher, the running Python.app executable and the loaded
  Python framework. The checker expects a framework installation.
* `rustc`, `rustdoc` and `cargo` from the same Rust installation, plus the
  compiler driver and LLVM libraries listed by `otool -L` on this `rustc`.
* `xcrun`, its selections for `clang`, `ld`, `nm`, `otool` and `lipo`, the
  Darwin runtime archive from Clang's resource directory and
  `/usr/bin/codesign`. The check requires `PATH` to select the
  system copies of `xcrun` and `codesign`.

If the recipe uses `--rust DIR`, give this checker the same option.
Both prepend that directory to `PATH`. With rustup proxies, set
`RUSTUP_TOOLCHAIN` to an installed toolchain for both commands or use
`--rust` with its actual `bin` directory. The checker uses `rustup which`
to hash the programs behind the proxies. An unqualified proxy can switch
to the nightly specified by
[AnTT](https://github.com/parasxos/rattle-arm64/blob/5682cfff3f6e0c4182c35f7bc048be98712c1c17/antt/rust-toolchain.toml)
when the build changes directories.

This control changed only the expected Clang digest. It exited with
status 1 and printed `Candidate differs in clang` on the trial Mac.

```sh
python3.15 -IB -c '
import json
with open("community/mac-reproduction/toolchain.json") as f:
    record = json.load(f)
record["sha256"]["clang"] = "0" * 64
print(json.dumps(record))
' | python3.15 -IB community/mac-reproduction/toolchain.py --manifest /dev/stdin
```

Run the [host and compiler checks](README.md)
separately for versions, SDK settings and the LLD used for compiler
generation. The Apple linker and LLD are different files. The fingerprint
does not cover every library, SDK file or environment setting. A match
alone says nothing about the output of an independent rebuild.
