# A write and its exit status in one signed Mach-O

[main.rt](main.rt) writes the two bytes `A\n` to stdout once. It returns 0
for a full write and 1 otherwise. Run from the checkout root with the
Apple Silicon 0.4.2 kit and its packed library proofs.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/output/check.py --kit "$kit"
```

[check.py](check.py) requires a fresh application verdict, O3 with no
fallback, the exact [build record](record.json) and a valid signature.
The Mach-O SHA256 is
`52a5bfa742f707813aa70e4428bf038be5655e20c340fe626ee12be28fd2effb`.
The script compares the linked guest text with the ELF, locates `main`
and `_write` by their ELF symbols and reads the instructions and the
initial stream word from the signed file.

[Output.checked](Output.antt) proves the following four outcomes. A host
reply supplies the value returned in X0. The host accepts that many bytes
from the request on success and none on error.

| Write reply | Accepted stdout bytes | Exit request |
| --- | --- | --- |
| 2 | `41 0a` | 0 |
| 1 | `41` | 1 |
| 0 | empty | 1 |
| −9 (EBADF) | empty | 1 |

## From the launcher to the exit request

For each reply the proof executes 270 instructions from `_rat_enter`.
It passes the entire A64 state from one block to the next. The modeled
gate replies are additional transitions.

The trampoline and launcher take ten steps to the ELF entry at
`0x100020210`. This O3 build follows the [baseline](../Constant.antt)
startup path, with different code and data addresses. It executes 144
guest instructions and four stubs of ten words each. At `BL main` it
checks PC `0x100020450`, SP `0x1ffffffc0` and X27 `0x1fc004010` before
continuing with the resulting state. Each outcome is also checked
separately from that BL with the same stack and bound.

The remaining 76 instructions cover the write and exit request.
The proof follows the store of both bytes, the call to `_write`, the patch at
`0x100020b68` and all ten stub words to `_rat_gate`. There it checks
X8 = 64, fd 1, count 2 and the saved X0. The output comes from memory
at X1. The modeled reply changes only X0 and the PC, resuming at the
address read from the frame. The proof follows the return, stream
check, comparison with 2 and restored stack through the exit stub.
It checks X8 = 94 and delivers the accepted bytes and X0 to **every**
observer of the pair. An unexpected PC or failed instruction stops the
path before the observer runs.

On 1 January 2027 the native kernel checked 125 modules and accepted
`Output.trial` without axioms. Replaying the same proof with B in place
of A must give `TypeMismatch` there. Separately, changing the immediate
that supplies A in a copy must fail the file reader. Only the original
program runs. The script observes `A\n` and exit 0 with a pipe, then an
unchanged empty file and exit 1 with stdout open read only. It does
not measure the error number or force a short write.

## Launch and gate assumptions

The slide is zero. X0 points at the stack at `0x1ffffffc0` and X1 at
the launcher. Memory holds the recorded `__rmeta` distance, the zero
stream word at `0x100030438`, one argument `x`, its path copy, an empty
environment and a null auxiliary vector. TPIDRRO_EL0 is `0x300000000`,
the key offset is 16 and its slot points to the frame at `0x300004000`.
The remaining initial state is arbitrary.

Each startup stub must reach `_rat_gate` with the expected request and
frame, including the saved X0. The model supplies 8 GiB of RAM and no
swap for `sysinfo`, a 64 MiB soft limit for `getrlimit`, `-22` for the
stack probe at `0x1fc002000` and success for the SIGPIPE request.
It models only the effects used here and resumes at the address read
back from frame offset 152.

The proof uses [Runtime](../Runtime.antt)'s two local Darwin instructions
and the A64 flat memory model. It trusts extraction, instruction placement,
the installed tools and the native checker extensions. It does not derive
this launch state from `LC_MAIN` or verify the compiler, the gate, Darwin or
actual process execution. The application verdict concerns MIR under the
ARM64 Linux model.
