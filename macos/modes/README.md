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

## Which functions used baseline?

Add `--functions` to a checked native build. It verifies the signature on
the Mac file and matches both the file and the compiler image to the build
record by SHA256. The JSON includes every named function in that image,
its image address, size in bytes, generator and role. A function left to
baseline has the compiler's reason when available. Read `record.retries`
for whole program changes, such as giving up on specialization.

Quick can retry with the baseline generator. After any reported Quick
retry the JSON keeps the requested level, marks the generator unconfirmed
and withholds the conditional Quick theorem. Function attribution and
logged replay refuse such builds before publication. This also applies
when a retry produced transformed MIR. O3 retries keep their own rules.

[One linked Quick example](quick/README.md) checks the generic call in
both MIR files and the specialized byte function in the signed file
with AnTT. [Follow its replay objects to the exit request](../proofs/quick/README.md)
for the scope of the file check and the remaining compiler assumptions.

`--strict` includes the same report. It asks Quick or O3 for
`--no-fallback` and also refuses a detected baseline function even if the
compiler gave no reason. The output path stays empty on refusal.

Try a generic function whose specialized copy needs too much stack.

```sh
cp macos/hosted/modes-example/copies.rt "$out/copies.rt"
printf 'copies copies.rt\n' > "$out/copies.crates"
build_rattle_mode -g o3 --functions "$out/copies.crates" -o "$out/copies" > "$out/copies.json"
codesign --verify --strict "$out/copies"
status=0
"$out/copies" || status=$?
test "$status" -eq 42
build_rattle_mode -g o3 --strict "$out/copies.crates" -o "$out/strict"
test ! -e "$out/strict"
```

On the 0.4.2 kit here the first build recorded two retries for
`copies::many`. The resulting signed file returned 42. The image had
seven ordinary O3 functions, two shared O3 wrappers including
`copies::many`, two baseline thunks and 136 linker routines. The strict
build returned 1 with “its stack frame is too large” and left no executable.

Attribution uses [entry patterns](../levels/levels.py) and compiler notes.
Thunks are always baseline. A shared O3 wrapper also starts with a
baseline frame. Its call and return sequence distinguishes it. Both are
allowed by the image check. A note alone can refer to a copy that never
reached the image. These observations depend on the current generators
and give no additional proof about the Mac file.

Quick also checks the verdict MIR against the receipt. The
[Quick reader](../../rattle/compiler/backend/aarch64/quick/src/from_mir.rt)
declines functions with generic parameters. The
[note collector](../../rattle/compiler/backend/build/specializing/src/fallbacks.rt)
skips these shared bodies before looking up the reason. For a baseline
entry without a note we infer this reason only when its exact name is
unique in the MIR, has generic parameters and has no copy suffix.
Strict still refuses the fallback. Other unexplained entries keep the
“baseline entry sequence, no compiler note” label.

On the 0.4.2 hello build, all nine such entries had one or two generic
parameters. For example, two entries named `os::thread_local::destroy`
had different addresses. Only the one with a baseline frame got this
reason.

## Which library functions did O3 take in a Quick build?

The [compiler](../../rattle/compiler/backend/build/specializing/src/backend.rt)
offers some [library functions](../../rattle/compiler/backend/build/specializing/src/offers.rt)
to O3 first. Quick can still take them if O3 declines. At entry,
[Quick](../../rattle/compiler/backend/aarch64/quick/src/emit/frame.rt)
pushes saved registers in pairs. [O3](../../rattle/compiler/backend/aarch64/o3/assemble/src/control.rt)
saves x30 in the last word of the frame with a single store.
The reader recognizes small immediate frames, with or without O3's
[stack check](../../rattle/compiler/backend/aarch64/o3/emit/src/rewrite.rt).
It leaves other ambiguous entries marked `quick or o3`.

In hello this identifies 13 O3 functions. Two leaf functions remain.
Both generators emitted exactly `mov x9,x0` followed by `ret` for an
identity function, and just `ret` for a function returning unit in a
separate test. The bytes alone cannot identify either generator there.

For a logged replay from the checkout, set `GEN` to the matching trusted
[compiler generation](../hosted/GENERATIONS.md) with its `generation.json`,
`rattle` executable and `objects/`. These build inputs are separate from
the installed kit. The command includes `--functions` and accepts `--strict`.

```sh
build_rattle_mode -g quick --replay-generation "$GEN" "$out/hello.rt" \
  -o "$out/traced" > "$out/traced.json"
```

[The helper](replay.py) uses the kit's checked driver and keeps its
verdict MIR and optimization hints for [a separate replay](replay.rt).
It compares the compiler's guest data and code through the end of guest
text, excluding the relocated syscall stubs. It checks each reused
object, interface and copied source against the generation manifest.
It reads the specializing crate from `$GEN/../sources` when available,
otherwise from the checkout. Both paths require the recorded digests.
Only a temporary copy of the specializing crate and a small diagnostic
program are compiled. The latter runs one worker and logs the item ID
when O3 succeeds or Quick accepts or declines. The replay has no proof.

The ordered crate graph must match the checkout and kit. Use a first
attempt success. Both the transformed MIR and the entire replay ELF must
match the checked receipt by SHA256. A successful O3 item must match a
unique name and size in the image. Ambiguous results and mismatches
stop the command before the output is published. `replay.log` records
the decisions and `replay_item` joins each matched row to that log.
The signed output is always the checked driver's own file.

On the 0.4.2 hello replay, O3 took all 15 library functions, including
the eight byte `core::num::bits::impl-u64::scatter` and four byte
`os::thread_local::destroy`. The latter had item ID
`14066779538132931534`. Quick declined the shared body with the same
name and ID `13747982801555108542`. The remaining entries were one
Quick main, nine baseline fallbacks, three baseline thunks and 438
runtime routines. See [the recorded decisions](hello-replay.json).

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
