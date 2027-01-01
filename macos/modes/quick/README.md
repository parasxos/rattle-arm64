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

## From the call to the exit request

[Follow the call from startup](../../proofs/quick/README.md) to check the
same signed program through the request to exit with 42. A separate
instrumented replay captures four linker inputs, including the byte
specialization. The resulting image must match the installed build exactly.
This assumes the installed tools, the field interpretation, file and symbol
extraction and the modeled replies from macOS.

The [single attempt proof](../../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md)
derives `HasQuickForm` from the successful Quick stage's contracts.
The full compiler's generated obligations remain unchecked. A 0.4.2
receipt does not record the original internal objects. An identical
replay cannot supply that missing history. A retry through another
generator gets no Quick claim.
