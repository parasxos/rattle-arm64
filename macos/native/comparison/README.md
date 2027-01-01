# Compare the three Mac generators

The first command checks archived **0.4.2** receipts and source files
even when run from a newer kit. The JSON fields `evidence.version` and
`evidence.source` identify 0.4.2 and its compiler revision
`5682cfff3f6e0c4182c35f7bc048be98712c1c17`.

The second command requires the [local preview](../../package/dev/PREVIEW.md)
with the 0.4.2 compiler and its packed core proof. It checks the kit's
`SOURCE` before building. With another kit, omit `--fresh` to read the
archive. Add `--case constant`, `--case retry` or `--case foreign` to
select one example.

```sh
rattle-mac replay --modes
rattle-mac replay --modes --fresh
```

Each row uses one source file, one crate name and the same core dependency
across modes. The JSON gives full SHA256 values. The table shows each
Mach-O digest's first twelve digits. The instruction counts come from
the separate kernel checks linked below.

| Example | Baseline | Quick | O3 | Shared evidence |
| --- | --- | --- | --- | --- |
| [Return 42](../../proofs/constant/main.rt) | `eb502f169088`, 220 steps | `06c8b75ff79b`, 230 steps | `84e4b6888472`, 210 steps | Same 117 verdict MIR bytes, native file checks, modeled request to exit with 42 |
| [Large copies](../../hosted/modes-example/copies.rt) | [`cf7d9cb4277b`](baseline.json), first try | [`eacf05947d37`](quick.json), two functions use baseline | [`52f3a0b5e524`](o3.json), third try | Same verdict MIR, native file checks |
| [C declaration](foreign.rt) | Unreached | Unreached | Unreached | [One refusal](foreign.json) at the common MIR verdict |

On both accepted rows the verdict concerns MIR under the ARM64 Linux
model. Each mode produces a different ELF and signed executable. The
[comparison](../compare_modes.py) pins the full receipts, compiler
revision, compiler, linker and reader, checks each source digest and
requires identical verdict MIR hashes across the three receipts.
It reports the transformed MIR hashes as recorded by the driver.
It does not independently recover those intermediate bytes.

With `--fresh`, the packaged 0.4.2 driver checks each application using
the packed core record. The original driver preserves the archived
Quick receipt format. The comparison ignores its coverage message.
It requires the complete receipt to match, verifies the signature and
[replays](../replay.py) the file check. The checked relink must be byte
identical. The stub branches and key loads must agree with the symbols.
The command neither runs the applications nor repeats the kernel proofs.
The `general_gap` and `fresh.first_missing_link` fields describe what the
driver and file replay alone leave open. The `archived_proof` field
reports the separate result specific to the constant file.

## What reached the exit request

All three constant builds succeeded on the first attempt without any
fallback. The kernel checks follow the exact path from `_rat_enter` to
`_rat_gate` with X8 equal to 94 (`exit_group`) and X0 equal to 42.

* [Baseline](../../proofs/README.md#a-checked-baseline-program-returning-42)
  checks the load through the return against six encoded words in
  `Constant.trial`. This covers a particular literal and frame slot.
* [Quick](../../proofs/quick/README.md) checks the direct return in
  `Quick.file` using an instrumented compiler generation and reconstructed
  link. It cannot recover the original worker's private objects or
  establish the general `HasQuickForm` premise.
* [O3](../../proofs/optimized/README.md) checks the original assignment
  and the transformed direct return in `Optimized.trial`. General
  preservation by the Mac passes before optimization remains open.

These examples assume the recorded launch at slide zero, one argument
`x`, empty environment, null auxiliary vector, stack and thread frame,
flat memory, instruction placement and four modeled replies for
`sysinfo`, `getrlimit`, the stack probe and SIGPIPE. They trust the
tools, extraction of proof inputs and native kernel extensions. They
leave the actual loader, gate, runtime and macOS exit outside the proof.

## What the controls exclude

For large copies, Quick leaves `copies::many` and `copies::same` to
baseline within the first attempt. In O3, the specialized frame of
`copies::many` is too large. The first retry keeps atomic operations
atomic. The next disables specialization and inlining. Only the successful
attempt has a checked file. No translation or exit proof for this example
is included.

The ordinary driver refuses the call to `foreign::declared_both` before
choosing a generator. Fresh comparison requires that diagnostic and no
MIR, image, executable or receipt. The [linked Boolean call](../../declared/README.md#a-linked-boolean-call)
uses a separate conditional verdict, adapter and C provider. That
specific call proof gives this ordinary build no foreign code coverage.

`rattle-mac replay --modes --require-whole-program` exits with status 1
before building and writes no report. O3's `--whole-program` selects a
compiler setting. None of the three receipts establishes a theorem
about a running Mac process.

From the checkout, run `python3 -IB macos/native/test_compare_modes.py`
for the receipt and refusal controls without a compiler.
