# Native AnTT checking and ARM64 cat replay

The standalone checker accepts core AnTT terms and checked modules. The Rattle
example here checks exactly the release's conditional ARM64 Linux `cat`
theorem. It needs a Linux handoff to elaborate the project. Arbitrary Rattle
source, the driver execution, the macOS translation, linker, shim and final
Mach-O remain outside this proof. Read the
[original theorem and its assumptions](../../rattle/compiler/backend/aarch64/proofs/cat/README.md).

## Mach-O entry and guest text

With the Apple Silicon kit installed, run from the checkout root.

```sh
python3 -B macos/proofs/entry.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

This separate check elaborates the writer's file model and examples with
`rattle-host`. It rechecks their dependencies and the named roots with
`antt-core --kernel new`, enabling the native number and text extensions.
No executable under test runs.

[Checked](../../rattle/compiler/backend/aarch64/macos/writer/specs/MacFileEntry.antt)
extends an [IsMacFile](../../rattle/compiler/backend/aarch64/macos/writer/specs/MacFile.antt)
witness with four independent expectations from a link. Supply the unslid
runtime PC, guest text address, linked code length and complete section
length including any inline stubs. The last two lengths exclude segment
padding. The additional check reads the first `__RTEXT` command and requires
its single `__text` section to start at the executable segment's address and
file offset. It checks the exact length and that it fits.

The [loader model](../../arm64-evidence/wc/src/MachO.antt) maps ordered,
nonoverlapping segments on 16 KiB pages. It takes one aligned `LC_MAIN`
offset relative to the segment holding the header and moves every segment
by the same slide. For every slide, `entry_at` gives the resulting runtime
PC. For every byte in the complete section, `text_at` proves that its
address is in the executable mapping and reads the corresponding byte
within the file. Over the linked code, `linked_at` recovers the image byte
outside the listed calls. The reader accounts for those calls separately.

The [fixture](../../rattle/compiler/backend/aarch64/macos/writer/specs/MacFileCases.antt)
has PC 1024 and guest text at 32768, with 8 bytes of code and a 40 byte
stub. The two controls change one encoded field each. Moving the entry
to 1028 keeps it aligned. Cutting the section to 44 bytes leaves the
segment intact. AnTT proves both fail the original claim. The standalone
kernel must also reject the unchanged proof at `Entry.trial` with a type
mismatch in each case.

The existing Rattle reader establishes `IsMacFile` alone. This command
checks the extra facts for the example. It does not derive the intended
values from arbitrary builds, prove the runtime's jump to the guest, or
make a claim about dyld, signing or actual execution.

## From the launcher to the guest, and a stub to its gate

```sh
python3 -B macos/proofs/runtime.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

This checks one fresh build of [hello](../hello.rt) with inline stubs. The
script links its baseline ELF image with `rattle-native --checked` and reads
the resulting files without running them. It prints their hashes and the
inputs it gives the kernel. The baseline build is unproved. The extraction
by [runtime.py](runtime.py), [holds.py](../../arm64-evidence/wc/relax/holds.py)
and `nm` is trusted.

[Runtime.antt](Runtime.antt) checks the PC at every word and requires every
step to succeed. Assume the loader places the recorded instructions at their
virtual addresses plus one common 16 KiB aligned slide below 2^45, rebases
the plain `_rat_entry` pointer and preserves the eight bytes at
`__TEXT,__rmeta`.

* Start at [`_rat_enter`](../../rattle/compiler/backend/aarch64/macos/gate.s)
  with the rebased pointer in X1, as the [C shim](../../rattle/compiler/backend/aarch64/macos/shim.c)
  passes it. The four instructions there and the six [launcher](../native/runtime.s)
  words reach the slid guest base plus the ELF entry. The path from
  `LC_MAIN` through C to that call remains outside the proof.
* Start separately at the first patched system call. The theorem `through`
  follows the branch and all ten words of the first inline stub to the
  slid [`_rat_gate`](../../rattle/compiler/backend/aarch64/macos/gate.s).
  Each block passes the whole resulting state to the next.
* The theorem `connected` joins this path to the runtime binding. The two
  signed displacements in the metadata resolve to the independently read
  symbols `_rat_key_offset` and `_rat_gate`. All ten words match the writer's
  `stub_words`. The branch goes directly to the gate, without a dyld import
  slot. Substituting `_rat_resume` fails both the binding and the branch
  claims. The kernel must also reject the substitution at `Runtime.gate`.

The [A64 decoder and steps](../../rattle/compiler/backend/aarch64/model/a64/src/Step.antt)
handle all but the first two stub words. The theorem `missing` checks that
the decoder returns `none` for both. The local Darwin step handles only
`0xd53bd070` (read TPIDRRO_EL0 into X16) and `0x927df210` (AND X16 with
`0xfffffffffffffff8`). Assume the read succeeds. Its value is an arbitrary
64 bit input independent of TPIDR_EL0. The theorem `prefix` proves that
these two steps advance the PC by eight and leave that input in X16 with
its low three bits cleared. Everything else in the state is unchanged.

This is control flow in A64's flat memory. It establishes no access
permissions, valid thread frame, gate behavior or execution on macOS.

## A checked baseline program returning 42

With the Apple Silicon 0.4.2 kit and its installed library proof records,
run from the checkout root.

```sh
python3 -B macos/proofs/constant.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

[The whole application](constant/main.rt) is a total function that returns
42. Its only dependency is core. The [build record](constant/record.json)
pins the source, compiler, verdict MIR, ELF, linker, file reader and Mach-O.
The Mach-O SHA256 is
`eb502f1690882b85538d40c343ae2a79e16592898348dae004130868ab984e3e`.
Add `--match FILE` to require that digest of another file before building.
Only the freshly built executable runs.

[The check](constant.py) requires a fresh application verdict under the
ARM64 Linux model. It compares all the recorded hashes, feeds the saved
MIR alone to [the baseline emitter](../package/dev/host/emit.rt) and
compares its guest text with the ELF. Each of the 9,628 words must agree,
with 22 system calls rendered as branches and return labels. The kit's
file reader must accept the Mach-O beside that ELF.

[Constant.answer](Constant.antt) checks a continuous path from
`_rat_enter` to the exit request under four modeled replies. The final
conjunct, `from_launch`, checks 220 instruction steps at slide zero.

* X0 supplies the new SP (`0x1ffffffc0`), X1 points to the launcher,
  and `__rmeta` holds the recorded distance. The stack contains one
  argument `x`, an empty environment, a null auxiliary vector and a second
  copy of `x` for the path. TPIDRRO_EL0 is `0x300000000`, the key offset is
  16 and that slot points to the frame at `0x300004000`. The remaining
  state is arbitrary.
* The ten trampoline and launcher words lead into 144 guest startup steps,
  including the string scans, stack calculation and branches. Each of four
  patches runs ten more stub words. At the gate, `service` checks the
  frame pointer, saved X0, call number and arguments. It resumes at the
  address read back from the stub's store at frame offset 152.
* At `BL main` the proof checks PC `0x100020280`, SP `0x1ffffffc0` and
  X27 `0x1fc004010`. It passes that state directly to `status`. The final
  26 steps include the return through the stack and all ten exit stub
  words. They reach `_rat_gate` with X8 equal to 94 (`exit_group`) and X0
  equal to 42.

The modeled gate replies preserve the remaining state and cover only
the effects used by this path. They supply 8 GiB of RAM and no swap for
`sysinfo`, a 64 MiB soft limit for `getrlimit`, `-22` for the stack
probe at `0x1fc002000`, and success for the SIGPIPE request. The
[shim](../../rattle/compiler/backend/aarch64/macos/shim.c) and
[gate](../../rattle/compiler/backend/aarch64/macos/gate.s) implementations
are outside this proof. The first three conjuncts retain the separate
[Runtime](Runtime.antt) slide results and the call example with SP
`0x200000000`, X27 `0x1ff800010` and arbitrary TPIDRRO_EL0.

[ConstantGenerator.joined](constant/ConstantGenerator.antt) connects the
verified MIR to the six instructions from the constant load through RET.
It checks both copies of the main item ID, the name, the packed signature,
and the exact two statements assigning a u8 constant to local zero and
returning it. The [MIR parser primitives](../../rattle/compiler/mir/specs/Internal/Parser.antt)
read the counted function, raw body and little endian operand from the
117 bytes of the fresh verdict. The operand supplies the value for a
specialized instruction selection with local zero at FP minus 24.
The repository's [lowering](../../rattle/compiler/backend/aarch64/virtual/specs/Lowering.antt)
and [encoder](../../rattle/compiler/backend/aarch64/assembler/specs/Encoding.antt)
compute the six words. They must equal the emitter output and the same
Mach-O words that `Constant.answer` executes. The decoded value and the
argument to the exit request must both equal 42.

The [core term](constant/answer.core.antt) names the MIR bytes, the first
startup patch and the MOV. A second verified build changes the contract
and implementation to 43. Only the literal and the checksum change in its
MIR. Substituting that MIR alone must fail at the kernel. Two other
controls redirect the `sysinfo` branch by one word or load 43. Each
altered Mach-O must fail the digest and file checks, and substituting
either instruction must give a kernel type mismatch.
[Recorded output](constant/check.txt) includes the MIR, words, kernel
summary, root and refusals. The observed exit was 42 with no output.

**The process theorem remains open.** This is translation validation
for one function. It trusts the application verdict, file extraction,
and the interpretation of the fixed MIR tags and frame layout.
It does not verify the general MIR decoder, compiler implementation,
or generation of the prologue, startup and stubs. The model assumes
instruction placement and flat memory. It does not derive this launch
state from `LC_MAIN`, establish a concrete
[MacLaunch](../../rattle/compiler/backend/aarch64/proofs/refinement/macrun_theorem/README.md),
or prove the operating system carries out the exit request.

## Follow a signed program from the launcher

Each example starts at `_rat_enter` with its recorded register and memory
premises. The checker follows the instructions to the exit request under
explicit host replies. The examples share a model. Each has its own file.

| What changes | Build | Steps | What the checker follows |
| --- | --- | ---: | --- |
| [One constant](constant/check.txt) | Baseline | 220 | The verified MIR literal reaches the exit request as 42 |
| [Same constant and a generic call](quick/README.md) | Quick | 230 and 242 | Decode and link the four replay objects in each example, then follow the signed file to the exit request |
| [The same constant](optimized/README.md) | O3 | 210 | The optimizer returns 42 directly and the signed file matches the public command |
| [Two calls](branch/README.md) | Quick | 263 | The same branch returns 17 and 25, which the caller adds |
| [One write](output/README.md) | O3 | 270 | A full write returns success. A short, empty or failed write requests exit 1 |

The write example emitted both bytes on a pipe. With a read only stream,
the same signed program emitted nothing and returned 1. The short and
zero length results are modeled replies.

## Build on Apple Silicon

Use a trusted checkout, Python 3, Xcode command line tools and the Rust
toolchain in [antt/rust-toolchain.toml](../../antt/rust-toolchain.toml).
Commands run from the checkout root. The installer uses Cargo's frozen release
build with the upstream lock file and profiles. If the registry cache is
empty, populate it on a machine with dependency access first.

```sh
(cd antt && cargo fetch --locked)
python3 -B macos/proofs/install.py "$HOME/bin/antt-core"
"$HOME/bin/antt-core" --kernel new --show Copy.post macos/proofs/copy.core.antt
```

Choose a new file in an existing directory. To build offline from a local
vendor directory, use `(cd antt && cargo vendor --locked --versioned-dirs "$CACHE")`
on the preparation host, copy the directory intact, then pass `--vendor "$CACHE"`
to the installer. Keep it outside the checkout.

The [Mac proof workflow](../../.github/workflows/mac-proof.yml) provides
a second route to the dependency cache. Its Linux job compares the vendored
package names, versions and digests with the same Cargo.lock, checks a
frozen build and uploads only the vendored sources and checksums for five days.
Use a trusted run matching the checkout. Compare your archive's SHA-256
with the value printed by its Linux job before extracting it. Pass the
extracted `vendor` directory to the installer. The native job repeats
the build on macOS and checks the Boolean contract examples separately.

The installer runs a small independent AnTT control. Copying one bit preserves
its value. Replacing the implementation with a constant must produce
an index or type mismatch at `Copy.post`. Both checks must finish before publication.
This tests native AnTT alone. The Rattle check follows separately.

The release [checker](../../antt/crates/antt-core/src/lib.rs) requires Linux
for `--kernel proved`. On macOS we explicitly select `--kernel new`, as in the
release's `check.sh`. Native extension implementations are trusted by that
kernel. See [core-checker.md](../../antt/docs/core-checker.md).

## Prepare the Rattle inputs on Linux

In a matching clean checkout with the release's working Bazel environment and
AnTT dependencies, use a fresh destination outside the checkout.

```sh
(cd antt && cargo build --locked --release -p antt-core)
python3 -B macos/proofs/handoff.py "$HOME/cat-proof"
```

This runs upstream `check.sh` in a fresh directory, keeps the checked modules
in dependency order, then runs `verify.sh write` to enforce the upstream MIR
pin and generate the Linux ELF. Transfer the directory privately. Obtain the
printed SHA256 over a trusted channel independent of the files. A manifest
hash identifies the handoff. Its authenticity depends on your Linux builder
and checkout. The exporter includes the proof, example sources and Cargo lock
digests alongside all exported file digests. Never use an untrusted executable,
handoff, compiler, cache or checkout.

## Replay and optionally link on macOS

Set `HANDOFF_SHA256` to the trusted digest. Omit the prefix and output to run
the check alone. With a [native bootstrap](../bootstrap/README.md) installed,
this one command checks the proof, runs a negative control and builds a new
Mac executable.

```sh
python3 -B macos/proofs/replay.py "$HOME/cat-proof" \
  --expect "$HANDOFF_SHA256" --checker "$HOME/bin/antt-core" \
  --prefix "$HOME/rattle-native" -o ./cat-mac
```

A fresh run invokes the native checker twice. The positive run requires
`Program.theorem` and `Instance.theorem` to match all 14 ordered crate names
and the pinned entry point, with no axioms at either root. It keeps the
release's step and 32 GiB memory limits, extension list and two permitted
ambient axioms. The negative run changes only the entry point in the theorem
statement and keeps the original proof. The checker must return a type
mismatch on `Instance.theorem`. A timeout, parser refusal or resource error
fails the run. This control changes a theorem statement, leaving the Rattle
source unchanged.

The optional build compiles the release's standalone ELF translator with
the assembly routine from the CLI. It drops the unused CLI file writer,
links with `cross.py` and tests a 64 KiB binary copy before publishing. The
result records `mach_o_proved: false`. The theorem assumes `IsBuiltFrom` in
the modelled ARM64 Linux environment. It gives partial correctness.

Add `--cache "$HOME/.cat-checks"` to opt into local receipt reuse. Use a
private directory (mode 0700) outside the handoff. The key covers the checker,
policy scripts, flags and trusted manifest digest. Each reuse validates all
input hashes and parses both stored transcripts again. It reports reused
evidence. This saves kernel runs, makes no new proof and provides no
protection against a malicious writer to your private cache. Omit the option
for a fresh run.

## Tests

```sh
python3 -B macos/proofs/test_proofs.py -v
```

Set `RATTLE_CORE` to the native checker path to run the real control.
Set `RATTLE_CAT_BUNDLE` and `RATTLE_BUNDLE_SHA256` as well for fresh replay
and reuse. Add `RATTLE_NATIVE_PREFIX` to also test the link and binary copy.
Missing prerequisites cause explicit skips. For source overlays, set
`RATTLE_PROOF_ROOT` to the matching repository root in tests and pass
`--root` to the commands.
