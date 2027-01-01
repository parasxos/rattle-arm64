# A linked Quick specialization

Run this from the checkout with the 0.4.2 Apple Silicon kit and its packed
core proof. The command checks [main.rt](main.rt) with the installed
driver and requires a first attempt success with `--no-fallback`. It
rebuilds the example, checks the Mac signature and compares all eight
input and output hashes with [the pinned receipt](record.json). It does
not rebuild the compiler or prove the standard library.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/modes/quick/check.py --kit "$kit"
```

[Specialized.linked](Specialized.antt) checks these facts together in AnTT.

* Both the verdict MIR and the generator input contain the same packed
  application crate. It defines a generic identity and a main that calls
  that item with type argument `u8` and value 42. The byte patterns follow
  [the MIR reader](../../mir/read.mjs). The proof checks the crate lists,
  leaving out trailers. The receipt pins the complete files.
* The three linked words for `app::identity` at ELF address `0x10030`
  return the input in X9 for every X0 below 256, with X30 pointing to
  the instruction after the call in main. This is the one byte instance.
* From the final call in `_start`, the extracted words call main, pass
  the stack check, branch to that instance, return twice and reach
  `_rat_gate` through the linked stub with X8 equal to 94 and X0 equal to
  that same 42. Each step checks the next PC. This uses unslid addresses,
  SP `0x200000000`, stack limit `0x1ff800010`, A64 flat memory and the
  [two local Darwin steps](../../proofs/Runtime.antt).

On 1 January 2027 the native kernel rechecked 125 modules with no axioms
in the root. Keeping the proof and changing its call target by one word,
the copy's MOV source from X0 to X1, or the claimed byte to 43 each gave
`TypeMismatch` at `Quick.trial`. Separately, the signed program exited
with 42 and no output.

## What remains open

This checks one concrete call and the exact code that implements it.
It trusts the installed tools, the interpretation of the packed fields,
the file and symbol extraction in [check.py](check.py) and the existing
[comparison](../../validate.py) of both functions across the link. It
does not establish the compiler's internal object history, reachability
of the call in startup, or execution by macOS.

The [general Mac theorem](../../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md)
still takes `HasQuickForm`. In particular,
[is_linked](../../../rattle/compiler/backend/build/specializing/lemmas/Joining.antt)
passes the result of `items_are_built_fast` straight to `fast_build`.
Its caller gets a Linux compilation result. The
[link contract](../../../rattle/compiler/backend/aarch64/link/src/lib.rt)
also supplies `IsLinkedBody`, but
[IsLinkOf](../../../rattle/compiler/backend/aarch64/codegen/specs/Internal/Pieces.antt)
retains only the static PIE and Linux loading facts alongside `can_link`.
A general proof must retain `AreBuiltFast`, `CanLink` and `IsLinkedBody`
for the same objects and bytes up to the successful Quick attempt.
The conditional theorem remains withheld after any reported retry.
