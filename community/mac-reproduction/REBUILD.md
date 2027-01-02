# Rebuild the 0.4.2 commands and libraries

Use a full clone of this repository with tag `v0.4.2`, an Apple Silicon Mac
with macOS 26 or newer and 30 GiB free. The builder writes a private
formula under its output directory. It leaves Homebrew alone.

## Results on 1 January 2027

All 20 build steps completed locally. Both compiler generations rebuilt
223 crates with zero checkpoint hits. The compiler executables and
generation receipts matched the original hashes at their respective stages.

| Comparison | Result |
| --- | --- |
| Tagged builder against the distributed kit | 37 of 39 files matched. The checker and hosted compiler differed. |
| Fixed date and directory against the distributed kit | 38 of 39 files matched, including all 21 library files. Only `bin/rattle-host` differed. |
| First host against a second fresh host in the same directory | The binaries, including their ad hoc signatures, matched exactly. |
| Two local kits assembled with those hosts | All 5,039 installed files and six compressed package resources matched. |
| [Full frozen rebuild](fixed-2027-01-01.json) against the two local kits | All 5,039 files and six package resources matched after rebuilding both compiler generations and the libraries from scratch. |

The [first comparison](rebuild-2027-01-01.json) includes step times, fixed
paths and hashes. The first two host builds shared a base and second
compiler generation. The full frozen run repeated all 20 stages in an
empty directory. All three builds used the same Mac and ran the packaged
test command. The 5,039 files exclude the separate proof archive.
No build substituted the published executable.

The trial uses a different build directory from the original release. Its
host SHA256 begins `116707cf`. The shipped host begins `6021289d`. The
original temporary path was not recorded. Neither installation comparison
justifies substituting one binary for the other.

## Prepare the seven inputs

If you already have [all seven inputs](0.4.2.json), skip to the
[frozen build](#run-the-frozen-recipe). Otherwise start from a trusted
checkout of this repository with the `v0.4.2` tag and the
[matching Mac tools](TOOLCHAIN.md). Keep your Homebrew installation.
The [0.3.2 Mac archive](https://github.com/parasxos/rattle-arm64/releases/tag/v0.3.2)
provides the two older compilers and the dependency notices.

Run this from the repository root. Choose a new directory for the inputs.

```sh
(
  set -e
  work=$(mktemp -d)
  seed="$work/rattle-arm64-0.3.2-macos.tar.gz"
  curl --proto '=https' --proto-redir '=https' -fLsS -o "$seed" \
    https://github.com/parasxos/rattle-arm64/releases/download/v0.3.2/rattle-arm64-0.3.2-macos.tar.gz
  python3.15 -IB community/mac-reproduction/recover.py "$seed" "$HOME/rattle-inputs"
)
```

[The helper](recover.py) checks the archive against its SHA256 before
unpacking it. It reads [three generated sources](GENERATED.md) from this
checkout and uses Homebrew Cargo to download the crates locked at 0.4.2.
Append `--vendor /path/to/vendor` for an offline run with those crates.
Both paths require the same tree digest.

The seed compiler builds the interfaces needed by `compiler/antt` and
generates the Rust bindings. Only their first comment differs from the
original supplied file. The helper restores that comment and checks the
digest before building the static archive offline. Rust includes vendor
paths in this archive. The helper maps the temporary vendor path back to
the recorded spelling at compile time. It never uses the original
directory or edits the compiled archive.

The command requires every digest to match before saving the inputs.
This step prepares the build. A second Mac still has to build the kit
and [compare its receipt](README.md#compare-a-second-mac-with-the-m2-max).

On 2 January 2027 the staged recovery on the original M2 Max matched
all seven pins. The 152,839,144 byte archive matched
`53c5503ad12c5a7a29d29762cb3b1c65e9fa4695dc76742aa21b062f56403270`.
The original builder’s copy served only as a comparison. The new build
used the published seed, 15 sets of interfaces, freshly generated bindings
and 21 Cargo dependencies. A file with the wrong seed digest was refused
before extraction. This covers the inputs for the January 1 build.

| Path under `inputs` | Required material |
| --- | --- |
| `kit/bin` | The pinned `rattle-host` and `rattle-bootstrap` seeds |
| `bundle` | The generated sources with their `SHA256SUMS` manifest |
| `antt` | The host archive `librattle_host.a` and `antt.shims` |
| `vendor` | The frozen Cargo dependency tree |
| `notices` | Notices for those dependencies |

Only use material you trust. Hashes identify the files you have. They
cannot establish how the original compilers or the AnTT archive were made.
See the [toolchain checklist](TOOLCHAIN.md) for what the host check covers.
The recipe uses code from this repository and these inputs. It does not
fetch another Rattle fork.

## Run the frozen recipe

Set `inputs` to the directory above. Run this from the root of a trusted
checkout containing the release commit and the current build scripts.
Use the tool versions below. The private directory
`/private/tmp/rattle-0.4.2-rebuild` must be free. Move any previous run
elsewhere before starting. The builder refuses an existing path.

```sh
(
  set -e
  inputs="$HOME/rattle-inputs"
  export PATH="$(brew --prefix rust)/bin:$(brew --prefix python@3.15)/bin:$PATH"
  python3.15 -IB -u community/mac-reproduction/reproduce.py --inputs "$inputs"
)
```

[The runner](reproduce.py) checks seven inputs, the generation settings,
16 tool files and the host build script. It checks out the pinned commit
locally and uses its release recipe. Only the copy of the host build
script outside the source tree changes. It fixes the compiler date and
workspace for step 6. The library bootstrap runs alongside the compiler
generations. Both must finish before the base archive is assembled.
The first probe deliberately fails to obtain the source ID. The runner
checks that specific failure and requires the other 19 steps to succeed.

To read the result again without rebuilding, run

```sh
python3.15 -IB community/mac-reproduction/compare_fixed.py /private/tmp/rattle-0.4.2-rebuild --json
```

[The comparison](compare_fixed.py) checks both generation records,
the digest of all installed file names and contents, and the six package
files against the [previous local builds](rebuild-2027-01-01.json).
It also checks which of the 39 published command, host and library files
differ. The separate proof archive, file ownership and timestamps are
outside this comparison. A second Mac is still needed for an independent
reproduction.

The [Linux verdict comparison](verdict/README.md) is a separate check
on the compiler inputs. On a completed frozen build, run

```sh
python3 -IB community/mac-reproduction/verdict/compare.py /private/tmp/rattle-0.4.2-rebuild/gen2/generation.json
```

## Inputs used on 1 January 2027

The seed kit identifies [7114c5508](https://github.com/parasxos/rattle-arm64/commit/7114c55084afe0d55b4663c2658c347ab14217e5).
The generated bundle identifies [770aa00d2](https://github.com/parasxos/rattle-arm64/commit/770aa00d271383e63fdb1323cd566a56c395f8bb).
Both commits are ancestors of 0.4.2 in this repository. The identifiers
describe the saved inputs. The pinned digests identify the actual files.

The [release recipe](https://github.com/parasxos/rattle-arm64/blob/5682cfff3f6e0c4182c35f7bc048be98712c1c17/macos/package/dev/build_release.py)
checks those inputs before building. The [seed reader](../../macos/rebuild/seed.py)
also checks the generated files against the bundle manifest. The supplied
AnTT archive is a trusted binary. Its exported symbols and the accompanying
shims are checked during generation. The host build uses the pinned
AnTT source, Cargo lock and vendored crates.

The local toolchain was macOS 27.3 on an M2 Max, Xcode 27.3 (27C47),
default SDK 27.3 (26C57), Python 3.15.2 and Rust 1.100.1. Both compiler
generations selected the Command Line Tools 26.5 SDK. Its settings and
the linker matched the original generation records. The original host's
full Xcode and SDK identities remain unknown. The [tool hashes](toolchain.json)
and [generation tools](0.4.2-delivery.json) distinguish these checks.
The OS, filesystem, system libraries and build tools remain trusted.

## Diagnose the original builder

The remaining steps explain the earlier measurements. Skip them for the
frozen recipe. These commands use the stable 0.4.2 Homebrew installation
for comparison. The host experiment needs the same private path, so move
the previous run first.

### Build in a separate directory

Run from the root of the current checkout. Set `inputs` to an absolute path.
This example uses Homebrew Python 3.15.2 and Rust 1.100.1. The source checkout
for the actual build stays at the release commit.

```sh
(
  set -e
  inputs="$HOME/rattle-inputs"
  rust="$(brew --prefix rust)/bin"
  export PATH="$rust:$(brew --prefix python@3.15)/bin:$PATH"
  python3.15 -IB community/mac-reproduction/check.py --host --inputs "$inputs" --generation-tools
  python3.15 -IB community/mac-reproduction/toolchain.py --rust "$rust"
  work="$(mktemp -d)"
  echo "Build directory $work"
  git clone --no-checkout . "$work/src"
  git -C "$work/src" checkout --detach 5682cfff3f6e0c4182c35f7bc048be98712c1c17
  (
    cd "$work/src"
    python3.15 -IB -u macos/package/dev/build_release.py "$work/out" \
      --version 0.4.2 --kit "$inputs/kit" --bundle "$inputs/bundle" \
      --antt "$inputs/antt" --vendor "$inputs/vendor" --notices "$inputs/notices" \
      --rust "$rust" --jobs 4
  )
  python3.15 -IB community/mac-reproduction/delivery.py \
    "$(brew --prefix rattle-arm64)/libexec" --rebuild "$work/out"
)
```

The first probe deliberately supplies a zero compiler ID. The recipe uses
its error to learn the ID of this source tree. The next step must start with
that ID. For later failures, look in `out/log/steps.tsv` and the log for
the failed step. Keep the output directory for inspection.

## What the comparison covers

The [comparison](delivery.py) checks the source revision, both compiler
generations and their receipts, their shared tool settings, the eight
commands, 21 library files and ten host files against the
[release record](0.4.2-delivery.json). It also checks the six compressed
files for the base kit, host and driver against the published SHA256
values. The proof records form a separate seventh download. They are
outside this build. The comparison reads outputs and cannot attest that
its caller rebuilt them or used a separate machine.


## Why the tagged builder produced different bytes

The signed checker and host have different sources of variation.

* The vendored mimalloc allocator uses `__DATE__` and `__TIME__` in
  `src/options.c`. The shipped checker contains `Dec 31 2026` and
  `14:23:53`. A build on 1 January put its own date and time in the
  string section. The Mach UUID and ad hoc signature changed as well.
  Clang can reproduce the original strings with `SOURCE_DATE_EPOCH=1798727033`.
  This value selects those strings in UTC. It does not date the original
  build. A fresh compile with that setting gave the exact published
  checker SHA256, including its signature.
* The [elaborator](../../antt/crates/antt-elab/build.rs) includes
  `CARGO_ENCODED_RUSTFLAGS` in its source stamp. The
  [host builder](../../macos/package/dev/host/compile.py) puts the paths
  of the vendor tree, temporary directory and source checkout in those
  flags. The default temporary path changes on every build. The stamp
  is part of the executable. It participates in deciding which proof
  artifacts are reusable. Keep that check in place.

## Repeat the host stage with fixed paths

The current builder has an opt-in `--fixed-workdir` switch. It creates
`host-build` inside the private staging directory and refuses an occupied
path. The default still uses a new temporary directory.

Use `out` for the absolute path to the previous build's output directory
and `inputs` for the same trusted inputs. This test reuses the second
generation. It builds the Rust bridge and the two executables twice in
empty workspaces on the same Mac. It changes only the host build script in
a separate checkout of the tag. The compiler and AnTT sources stay fixed.

```sh
(
  set -e
  export PATH="$(brew --prefix rust)/bin:$(brew --prefix python@3.15)/bin:$PATH"
  export SOURCE_DATE_EPOCH=1798727033
  root=/private/tmp/rattle-0.4.2-rebuild
  mkdir -m 700 "$root"
  python3.15 -IB community/mac-reproduction/check.py --host --inputs "$inputs" --generation-tools
  cp -R "$inputs/vendor/" "$root/vendor"
  git clone --no-checkout . "$root/src"
  git -C "$root/src" checkout --detach 5682cfff3f6e0c4182c35f7bc048be98712c1c17
  cp macos/package/dev/host/compile.py "$root/src/macos/package/dev/host/compile.py"
  cd "$root/src"
  for n in 1 2
  do
    python3.15 -IB macos/package/dev/host/compile.py "$root/stage" \
      --fixed-workdir --vendor "$root/vendor" --generation "$out/gen2" \
      --receipt-sha256 f176cd174134e778c371f6a6e0aab58f5310cf7f3d97a1f1cfabfac52890054a
    mv "$root/stage" "$root/build-$n"
    shasum -a 256 "$root/build-$n/bin/"*
  done
  diff -qr "$root/build-1" "$root/build-2"
  cmp "$root/build-1/bin/antt-core" "$(brew --prefix rattle-arm64)/libexec/bin/antt-core"
)
```

All three absolute paths matter. Reuse them on the second build.
The two trees remain in the build directory for inspection. This check
leaves the Homebrew installation untouched and publishes no packages.

## Assemble and compare the two kits

Keep the clean 0.4.2 checkout from the first build. Use its absolute path
for `src`. The two host builds above used a separate checkout.

[repack.py](repack.py) calls the tagged builder's packaging, installation,
source check and installed test command. It expects trusted local inputs
and runs the programs it builds. Each kit gets its own host binaries and
driver. Both use the same rebuilt base, generated library sources and logic
files. The private formula refers to a local archive commit, so compare
the files that it installs.

```sh
(
  set -e
  export PATH="$(brew --prefix rust)/bin:$(brew --prefix python@3.15)/bin:$PATH"
  root=/private/tmp/rattle-0.4.2-rebuild
  for n in 1 2
  do
    python3.15 -IB community/mac-reproduction/repack.py "$src" "$inputs" \
      "$out" "$root/build-$n" "$root/kit-$n"
  done
  diff -qr "$root/kit-1/prefix" "$root/kit-2/prefix"
  for part in "$root/kit-1/files/"*.tar.gz "$root/kit-1/files/"*.tar.xz.?
  do
    cmp "$part" "$root/kit-2/files/${part##*/}"
  done
  python3.15 -IB community/mac-reproduction/delivery.py "$root/kit-1/prefix"
)
```

The last command checks a different claim. It compares with the published
kit. A local repeat can succeed while this command identifies a difference
from the published host. Keep both results.
