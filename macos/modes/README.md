# Pick a Mac code generator

Build the same program for Apple Silicon with different generators. The
default checks program MIR. Each successful command prints a JSON receipt
with its target, linker, proof scope and output SHA256. Read compiler
diagnostics on stderr. Choose a new output file for every build.

The new launcher includes `rattle-mac mode`. Homebrew 0.4.2 predates this
command. To try it from this checkout with that installation on macOS 26
or newer, use the following shell function from the repository root.
It leaves the installation unchanged.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
build_rattle_mode() {
    "$kit/tools/python3" -IB macos/modes/mode.py --kit "$kit" "$@"
}
out="$(mktemp -d)"
cp macos/hello.rt "$out/hello.rt"
build_rattle_mode "$out/hello.rt" -o "$out/app"
"$out/app"
```

With a kit that lists `mode` in its help, replace `build_rattle_mode`
with `rattle-mac mode`. Keep the sample in a fresh directory since the
proof driver also reads any nearby `proofs/` and `specs/` directories.
Expect `Hello from ARM64`.

| Choose | Compiler | Linker | Proof scope |
| --- | --- | --- | --- |
| default | native baseline | rattle-native | program MIR |
| `-g quick` | native Quick | rattle-native | program MIR |
| `-g o3` | native whole program O3 | rattle-native | program MIR |
| `--unproved` | baseline | recorded by the baseline driver | none |
| `-g quick --unproved` | native Quick | Apple via Clang | none |
| `-g llvm --unproved` | [LLVM O3 subset](../llvm/README.md) | Apple via Clang | none |
| `-g mixed --unproved` | per crate | Apple via Clang | none |

Every row targets arm64 macOS 26. The Apple routes need the Xcode Command
Line Tools. The checked verdict is under the ARM64 Linux model. It does
not prove a running Mac process. Read `record.coverage` for generator
assumptions and `record.fallbacks` for notes on checked builds.

```sh
build_rattle_mode -g quick "$out/hello.rt" -o "$out/quick"
build_rattle_mode -g o3 "$out/hello.rt" -o "$out/o3"
"$out/quick"
"$out/o3"
```

The LLVM path translates a single `evaluate(u32)` function into LLVM IR.
A C main passes one unsigned decimal argument and prints the answer.

```sh
build_rattle_mode -g llvm --unproved macos/llvm/example.rt -o "$out/evaluate"
"$out/evaluate" 5
"$out/evaluate" 320
```

## Mix crates

A baseline caller can consume a Quick dependency over an O3 library.
Unspecified crates use O3. Give `--crate` once for each override,
including any library override. Names in the receipt are the requested
levels. Read the notes for functions left to baseline. A note does not
establish that a function survived linking.

```sh
printf 'helper helper.rt\napp main.rt helper\n' > "$out/app.crates"
printf 'pub fn value() -> u8 { 42 }\n' > "$out/helper.rt"
printf 'fn main() -> u8 { helper::value() }\n' > "$out/main.rt"
build_rattle_mode -g mixed --unproved --crate helper=quick --crate app=baseline \
  "$out/app.crates" -o "$out/mixed"
status=0
"$out/mixed" || status=$?
test "$status" -eq 42
```

The example intentionally returns exit status 42. A Quick or O3 caller
needs versioned bodies from each dependency. Changing the helper to
baseline and the caller to O3 fails before compilation. LLVM cannot be a
crate setting. A missing `--unproved` on LLVM or mixed, unproved native
O3 and selecting two generators are also errors. Nothing silently switches
from a checked build to an unchecked one.

Run `python3 -B macos/modes/test_mode.py` for graph and refusal tests
without compiling. The [hosted compiler matrix](../hosted/MODES.md)
covers the underlying object commands in more detail.

## Local trial

On 1 January 2027 on an M2 Max with macOS 27.3, the installed 0.4.2
driver built and ran hello through the three checked generators. Its
records identified the native linker and no fallback notes. A staged
launcher over that kit also ran the default, both unproved hello builds,
the LLVM example (55 and 921), and the mixed example (exit 42). The
unsupported dependency direction and checked LLVM request both exited 2
without an output. `xcrun vtool -show-build` reported a minimum of 26.0
on each program. This was a local run on one Mac.
