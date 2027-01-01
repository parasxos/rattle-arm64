# Tests outside rattle/tests on Apple Silicon

On 1 January 2027 the Mac matched **130 baseline program outputs and exits** and
**70 compiler diagnostics** outside the [program suite](../README.md).
Both [whole program O3 cases](o3.json) passed separately on the same kit.
The Darwin test build ran all three upstream tests with the bootstrap
allocator installed globally. The unadapted Linux build still crashes on Mac.
[Cases](cases.tsv) retains the baseline results and exclusions.
[Run excerpts](run.txt) cover the other checks.

The source was [0.4.2](https://github.com/parasxos/rattle-arm64/tree/5682cfff3f6e0c4182c35f7bc048be98712c1c17)
on macOS 27.3 (26C62), arm64, Python 3.11.2. All eight kit binaries and 21 library
files matched the [delivery hashes](../../../community/mac-reproduction/0.4.2-delivery.json).
Rust and Cargo were Homebrew 1.100.1. AnTT pins nightly-2026-08-15.

## What ran

| Area | Primary Bazel labels | Fresh Mac checks |
| --- | ---: | --- |
| Compiler | 857 | 45 baseline programs, two separate O3 programs, 69 diagnostics, three statement comparisons. The runtime checks including sockets passed, as did six manifest, four fingerprint and 15 reuse tests. |
| Library | 85 | 81 baseline programs including the local DNS server and signal test, one diagnostic. Includes all seven arena, one bump and four heap programs. |
| Examples | 10 | All four direct program cases, chunks, ray tracer flaws, rounding and vote. |
| Tools | 19 | The original float constants shell check found all 1,863 entries in core from a baseline build. Its Bazel build requests O3. |
| Bootstrap image | 2 | Rust memory passed copies, moves, fills and comparisons. The Darwin build passed all three global allocator tests, a routing check and three direct checks. Both negative controls caught the intended failure. |
| Mac bootstrap | separate | Eight orchestration, seven cache and three stage 1 tests. The real serial and parallel builds each printed 41, produced identical 421,020 byte files and rejected a bad dependency. |
| AnTT | separate | 2,293 core texts, 16 appendvec and 92 terms library tests. |

[portable.py](portable.py) lists the 973 direct declarations, expanding the
BUILD comprehensions and printing each primary test label. It counts manual
and platform restricted tests. It counts one program per declaration, omitting
extra generator and interpreter targets of the macro, suite aliases and
proof actions on ordinary builds. Three local compiler case runners have
their own kind. The separate Cargo inventory lists 299 test targets from
26 packages, comprising 271 integration targets, 24 libraries and four binaries.
These are different units. No overall pass percentage follows from the table.

The baseline driver used the installed bootstrap compiler and library.
The checks used declared stdout bytes, input, shell status, limits and a
scratch directory argument. A signal has shell status 128 plus its number.
The hosted compiler ran the diagnostic rule's `object --baseline` command.
It had to exit 1 and match every byte of stderr. No Bazel proof ran.
The statement scripts compare text. The orchestration and cache unit
tests use substitutes. The stage 1 tests do no compiler rebuild.

Of five baseline exclusions, the two O3 cases ran separately. One
requires x86-64 address space. Two require custom table space and limits
on virtual memory that the Mac shell refuses. The library's distinct
`std/tests/large_swap` and `threads/deep_join` cases did run. A matching exit
does not establish that the Mac guest respects the shell's stack limit.

## Evidence reused

The fresh `antt-core --kernel new` run matched the first three columns of the
[Linux fixture record](../../../arm64-evidence/dr/fixtures/results.tsv) byte for
byte, including the header. Its SHA256 was
`e658304028f0dae016151c0a264fa4a9b9eaa0b290c0df772ac56687f09b4d94`.
1,012 positives were accepted directly and 102 after allowing the named
axioms. Two positives, `OwnConstructorNamedPrimTwin` and
`UsersNameUnderPrimTwin`, were refused as inputs under the reserved name
`Prim`. All 1,177 negatives matched, 104 in the reader and 1,073 in the
kernel. Both controls and 18 repaired negatives behaved as expected.
This checks the header verdicts. Normal forms and surface fixtures still
need Cargo's fixture gate. Only Linux ran the proved kernel.

The 14 [earlier compatibility checks](../../proofs/compatibility/README.md)
used the same Mac checker. Every input hash still matches this revision.
Those checks include different flags on the same files, so they are kept
separate. [Quick](../../modes/quick/record.json) and
[O3](../../modes/optimised/record.json) also record the release compiler,
as does the [smaller program comparison](../../sample/run.txt). They
remain evidence for those cases only. The large [program run](../results/details.json)
used sources at `7ae0392ad679` and a different compiler. Its totals stay
with that run. None of those programs were rerun here.

## List or check without compiling

From this checkout, extract a fresh copy. The script expects this trusted
archive and checks the label inventory. It does not authenticate edits to
the extracted sources. The `--cargo` option lists commands
for use in `antt/`.

```sh
REV=5682cfff3f6e0c4182c35f7bc048be98712c1c17
HERE="$PWD/macos/suite/coverage"
WORK=$(mktemp -d)
mkdir "$WORK/src" "$WORK/out"
git archive "$REV" antt arm64-evidence/dr/fixtures macos/bootstrap macos/cross.py \
    macos/from-antt macos/host macos/observe/calls.tsv macos/hello.rt \
    rattle/bootstrap/image rattle/compiler rattle/examples rattle/library \
    rattle/tools rattle/third_party | tar -xf - -C "$WORK/src"
python3 -B "$HERE/portable.py" "$WORK/src" > "$WORK/labels.tsv"
python3 -B "$HERE/portable.py" "$WORK/src" --check
python3 -B "$HERE/portable.py" "$WORK/src" --cargo > "$WORK/antt-commands"
python3 -B "$HERE/test_portable.py"
```

`--check` checks the saved rows against declarations and fixtures, including
exclusions, missing rows and duplicate labels. It checks the AnTT digest
and the 14 prior inputs. With `--kit` it checks the installed hashes too.

## Replay the portable groups

These commands run unproved code, including local sockets. Use a disposable
environment with Python 3.11 or later, the Apple command line tools, Cargo,
rustc and the matching kit. [groups.sh](groups.sh) collects the commands
used separately for the auxiliary checks. The AnTT Rust builds may fetch
locked dependencies. No full compiler build is needed.

```sh
export KIT="$(brew --prefix rattle-arm64)/libexec" OUT="$WORK/out"
python3 -B "$HERE/portable.py" "$WORK/src" --kit "$KIT" --run errors_test > "$WORK/errors"
python3 -B "$HERE/portable.py" "$WORK/src" --kit "$KIT" --run program_test --jobs 2 > "$WORK/programs"
LC_ALL=C sort "$WORK/errors" "$WORK/programs" > "$WORK/measured"
tail -n +2 "$HERE/cases.tsv" | cmp - "$WORK/measured"
(cd "$WORK/src" && bash "$HERE/groups.sh")
```

### Whole program O3

The [O3 replay](o3.py) reads just the two declarations and their program
sources from the pinned Git revision. Use the 0.4.2 kit with its matching
proof records. From this checkout run

```sh
python3 -B macos/suite/coverage/o3.py "$(brew --prefix rattle-arm64)/libexec"
```

A separate check matched all 39 files in the delivery record. Both
programs ran as arm64 Mac executables with empty stdout and stderr.
The [O3 record](o3.json) keeps these results separate from the baseline.

* `exposed.o3_test` returned 2. `rattle-mac --o3 --no-fallback` reused the
  packed core proof and recorded a successful first attempt with
  `-O3 --whole-program`, no retries and no fallbacks. Two builds produced
  identical verdict records and executable hashes. The verdict checks
  the program's MIR under the ARM64 Linux model. This run leaves the
  [Mac launch and compiler assumptions](../../native/report.py) unchecked.
* `wide_fields_optimized_test` returned 0. Its rule sets `proved = False`.
  The launcher refused `--unproved --o3` with exit 2. The same kit's
  `rattle-host build --unproved -O3 --whole-program --no-fallback --notes`
  accepted the full library graph. Its only note said the build checks no
  proof. `rattle-native --image` wrote the Mac executable from the ELF.
  Early runs with different absolute source paths had different hashes.
  Both files include the source filename, so the replay passes `src/main.rt`
  relative to the project.

### Global allocator on Darwin

From a checkout with the pinned allocator files, run the focused test with
the Apple command line tools, rustc and Python. For a different checkout,
replace `.` with the extracted `"$WORK/src"` above. The same check runs in
`groups.sh`.

```sh
python3 -B macos/suite/coverage/allocator.py .
```

[allocator.py](allocator.py) checks both source hashes. Its temporary global
build preserves the complete upstream test file, including
`#[global_allocator]`. It changes two platform dependencies in the temporary
allocator source. It uses Darwin's private anonymous mapping flags and
imports the [inline lock](allocator_lock.rs) in place of Rust's mutex.
The script checks the SDK's lock size, alignment and initializer as well as
the mapping, protection and advice constants. The bootstrap allocator
routines, production sources and Linux defaults stay unchanged.

The process listed all four tests. A fresh process passed the three upstream
tests for size classes, thread churn and span reuse. A fourth test observed
a 64 KiB `Vec` taking its size class lock. This size exceeds the local cache
threshold. A control changed only the global allocator to `System` and the
probe failed at that assertion as expected.

The direct build still uses Rust's mutex and `System` for the harness. It
calls the allocator explicitly for the 1,000 and 3,000 byte blocks that the
upstream span test allocates through `Vec`. It checks both ends, frees the
blocks and checks for released spans in the pool. Changing one live byte
fails the first byte assertion. Neither build measures pages reclaimed by
the OS or tests the Linux bootstrap image.

### Original global allocator failure

Rust 1.100.1 selects a futex mutex on Linux and a pthread mutex on Darwin.
In the installed Rust sources, `std/src/sys/sync/mutex/pthread.rs` calls
`Box::pin` on first use in `Mutex::get`. The allocator needs the class lock
to refill a block, but creating that lock requests another block. The crash
stack alternates `refill` and `OnceBox::initialize` until SIGSEGV. Changing
only the mapping flags from `0x22` to `0x1002` reproduced the crash.

The Darwin test lock stores an `os_unfair_lock` inline. Acquiring it needs
no box. Its guard cannot move to another thread. This lock does not poison
on panic. To reproduce the original failure separately, run the following
in the extracted tree.

```sh
cd "$WORK/src"
rustc --edition 2024 --test -O -Cllvm-args=-opt-disable=ipsccp,argpromotion \
    -Cllvm-args=-opt-bisect-verbose=false rattle/bootstrap/image/allocator.rs -o "$OUT/allocator"
(ulimit -c 0 && "$OUT/allocator")
```

## Remaining work by component

Owners below are the responsible source components. These are replay
commands, with no new Linux result claimed. Use a full checkout at the
revision above. For Bazel run from `rattle/` with the matching Linux
`build/rattle`. Name manual labels explicitly. See the [AArch64
prerequisites](../../../rattle/compiler/backend/aarch64/BUILDING.md).

| Owner | Dependency or gap | Command |
| --- | --- | --- |
| Compiler and Bazel harness | Linux build graph, including 208 printing cases, 73 crate harnesses, 13 Rust facade tests and the local case runners | `bazel test --define checked=off //compiler/...` |
| Compiler proofs | Theorem and verdict suites, including manual labels | `bazel test //compiler:proved //compiler:verdicts` |
| AArch64 backend | Linux proof view and explicit replay of both kernels | `bazel test --define=a64_logic=on --disk_cache= //compiler/backend/aarch64:proved //compiler/backend/aarch64:twins_test` then the ten explicit labels below |
| Compiler optimization | Linux Bazel replay of the two Mac O3 results | `bazel test //compiler/backend/abi/tables/tests/wide_fields:wide_fields_optimized_test //compiler/backend/tests/exposed:exposed.o3_test` |
| Library | Linux virtual memory limits, plus the Intel address space case on x86-64 Linux | `bazel test //library/std/tests/threads/left_stacks:left_stacks_test //library/std/tests/threads/released:released_test //library/std/tests/remapping:remapping_test` |
| Examples | exprc executes its emitted x86 Linux image. The ray tracer demo compares several renderers using GNU utilities. Verdicts and migration need the build graph. | `bazel test --define checked=off //examples/... //examples/migration:migration_test` |
| Tools | ELF instrumentation, MIR and object files for stack depth, format and frame harnesses. The unwinder needs AArch64 Linux with GDB. | `bazel test --define checked=off //tools/...` then `bazel test //tools/gdb/tests:unwind_test` |
| Bootstrap image | Linux allocator flags and mutex behavior | `bazel test //bootstrap/image:allocator_test //bootstrap/image:memory_test` |
| AnTT | Linux proved kernel. The remaining Cargo targets are unmeasured here and may be portable. From `antt/` | `cargo test --locked -p antt --test fixture_gate` and `cargo test --locked --workspace` |
| Bootstrap | Linux self rebuild compares stages 4 and 5. The two host handoff needs ARM64 Linux with 4 KiB pages and LSE. | `./bootstrap.sh` then from the repository root `JOBS=2 bash macos/bootstrap/linux.sh "$HOME/rattle-handoff"`. Transfer and verify the [handoff](../../bootstrap/README.md), then run `python3 -B macos/bootstrap/mac.py "$HOME/rattle-handoff" "$HOME/rattle-native"` on the Mac. |

For the ten manual replay labels, use the inventory from the first block
and an absolute path for `WORK`. From `rattle/` on ARM64 Linux run

```sh
awk -F '\t' '$2 == "kernel_replay_test" {print $1}' "$WORK/labels.tsv" |
    xargs bazel test --define=a64_logic=on --test_env=RATTLE_REVISION="$(git rev-parse HEAD)"
```
