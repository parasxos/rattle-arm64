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

The proof executes 76 instructions from `BL main` at `0x100020450`.
It follows the store of the two bytes, the call to `_write`, the patch at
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

The proof assumes slide zero, SP `0x1ffffffc0`, X27 `0x1fc004010`, a
zero stream word at `0x100030438`, TPIDRRO_EL0 `0x300000000`, key offset
16 and frame `0x300004000`. Other initial state is arbitrary. It uses
[Runtime](../Runtime.antt)'s two local Darwin instructions and the A64
flat memory model. It trusts extraction, the installed tools and the
native checker extensions. Startup to the BL, the gate implementation,
Darwin and actual process execution remain outside the theorem. The
application verdict concerns MIR under the ARM64 Linux model.
