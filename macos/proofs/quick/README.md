# From Quick objects to the exit request

One program returns 42 directly. The other passes 42 to a generic function.
If a compiler replaced both programs with a constant, checking the exit
status would miss the difference. Here the second file must actually call
the byte specialization and return through it.

The [compiler proof](../../../arm64-evidence/quick/quick-run/README.md)
answers a separate question. Given the successful Quick stage's two
contracts and the foreign code premises, it derives the specialized form
and link for the bytes that attempt returned. A baseline retry cannot
inherit the Quick result. The file checks below use the earlier 0.4.2 kit.

Use the 0.4.2 Homebrew kit with the packed core proof and a trusted
[0.4.2 rebuild](../../../community/mac-reproduction/REBUILD.md). Set
`out` to the build output containing `gen2` and `sources`. The current
checkout can be ahead of the release. The diagnostic reads the version
of the linker and specializer that produced that generation.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/quick/check.py --kit "$kit" --generation "$out/gen2"
```

Add `--case constant` or `--case identity` to select one program.

| Example | Instructions from the launcher to the exit request | Application object |
| --- | ---: | --- |
| [Same source as baseline](../constant/main.rt) | 230 | 91 bytes with one definition |
| [Generic identity](../../modes/quick/main.rt) | 242 | 222 bytes with a relocation to a second definition |

## What came from the build?

[The check](check.py) requires a first Quick attempt with no fallback,
the matching [constant](record.json) or [identity](../../modes/quick/record.json)
receipt, the native file check and a valid signature. It compares all eight
input and output digests and requires identical quoted modules at the MIR
and executable verdicts. The constant case also checks the source and
verdict MIR against [baseline](../constant/record.json).

[The replay](objects.py) pins the second compiler generation and compares
its guest code and data with the installed compiler. It uses the original
verdict MIR and optimization hints in a private diagnostic with one worker.

1. At `Worker::add`, [record the result](worker.rt) of direct compilation.
   It contains the id, origin, complete packed MIR and unrelocated code.
   The Quick path calls `flat::Backend::compile_code`. An offered function,
   a missing direct result or another generator's trace fails this check.
2. At [link entry](capture.rt), serialize all four objects, decode them and
   link them again. Let the original link continue on the in-memory list.
   Both runs must use the [pinned objects](objects.json) in order. The
   last three match across examples. A changed first byte makes each
   object unreadable.
3. After `executable_beside` succeeds, [record the accepted versions](versions.rt)
   and the linked image. Require a single accepted link, no retries,
   no fallbacks and no one-pass functions. The accepted image, the
   reconstruction and the replay's returned image must all match the
   checked ELF byte for byte. The transformed MIR must match too.

This is a successful, instrumented build in its own right. It uses the
release sources at `5682cfff3`. The current checkout adds proof clauses in
`specializing/src/{lib,verdict}.rt` and has its own AArch64 `relink.rt`.
The diagnostic uses a full link. The proof predicates below are unchanged
from that release.

## What the kernel checked

[Answer](Answer.antt) connects the baseline source's quoted application
and core to the two Quick MIR payloads, excluding their checksum bytes.
The source assigns 42 and returns a copy. The accepted share lists just
one direct version. Its worker returns 42 directly. Both programs return
that byte under Rattle's denotation. The worker's eight code bytes match
the first object at byte 29, the A64 encoding of `MOVZ X9, #42` and
`RET`, and the words in the signed file.

[Instance.Form](Instance.antt) checks the generic source and the actual
change. The transformed MIR still contains the original generic function.
The worker records and verdict give the specialized bodies and summaries.
The caller now calls id `890338538787183432` without type arguments.
The copy has origin `12331758005275093208`. Its description names the
source identity at `u8` and matches the called instance.

The checker takes `AreInstances`, `CallsInstance`, `Starts`, `DeclaresAmong`
and `only_kept` from the compiler sources into a small module. The proof
checks freshness, the replacement call, layouts, absence of table copies
and pruning of the specialized program for every function id. It checks
the actual call and return for 42 and both bodies for every byte argument.
The source reserves a frame and tables. The direct code needs just a frame.

[Derive.specialization](Derive.antt) supplies the specialization and
pruning fields of [`AreBuiltFast`](../../../rattle/compiler/backend/aarch64/proofs/specialized/specs/Driver.antt)
for that identity example. [The checker](derive.py) mounts the compiler's
`Specializes`, `AreSpecialized`, `Improves`, `Replaces` and `Hides` definitions,
including the full operation relation. Both direct versions refine their
source functions for every argument list, expected result type and set of
known blocks. The caller changes its call target and checks the byte
returned. The copy needs no temporary local. The proof includes bad
arguments, incorrect return types and bad answers to the call.
`KeepsDeclared` uses the compiler's reachability rules and the empty
instance table. The two retained functions satisfy `CallOnly` for every
choice of admitted calls.

[Identity](Identity.antt) checks both code spans at object offsets 29
and 140, the call placeholder, relocation and target definition. The
linked call advances six words to the copy. The [machine proof](../../modes/quick/Specialized.antt)
checks the copy for every byte input.

Both statements use [the same entry and exit checks](Shared.antt).
They parse the extracted text command, follow [startup](../branch/Startup.antt)
with four modeled replies, execute the application and check that
the exit request carries 42 in X0 and in the saved frame. On 1 January
2027 both roots passed the native kernel with no axioms. Changing the
constant to 43, moving X1 instead of X0, or changing only the worker's
origin gave `TypeMismatch`. So did a simulated retry through baseline,
even with Quick still requested. Separately, both signed programs exited
with 42 and no output on Apple Silicon.

## Limits

The evidence trusts the kit and release generation, instrumentation,
serialization and object reader, the mapping of receipts and extracted
bytes into proof inputs, symbol and instruction placement, flat memory,
the launch state, thread register and host replies. Identical images
cannot recover the original invocation's private objects. The proof
checks this concrete program and link through the exit request. It does
not prove macOS behavior or establish the compiler's general
[`HasQuickForm`](../../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md).
The open field of `AreBuiltFast` is `hold`. It requires
[`HoldsProgram`](../../../rattle/compiler/backend/aarch64/codegen/lemmas/Linking/Program.antt)
for these objects, including the code plans, runtime and table fills.
The link comparison also leaves `IsLinkedBody` open.
