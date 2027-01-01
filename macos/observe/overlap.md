# Which linked instructions do the two compare paths use?

On an Apple Silicon Mac with the Homebrew 0.4.2 kit, from the checkout root, run

```sh
python3 -B macos/observe/overlap.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

[overlap.rt](overlap.rt) starts a thread that reads the upper four bytes of an
immutable u64. The owner loads all eight bytes, tries to change a separate
flag from 0 to 9, then stores a private copy of the word. The flag starts at 5.
The owner repeats with expected value 5. A success adds 100 to the returned old
value so the two paths print different results. A SeqCst load follows each try.

**Mac run.** The two lines of stdout below and exit status 0 are the hardware
observations. The program was built with the baseline compiler without a MIR
proof. The kit's `rattle-native --checked` compared the written file with the
input image. See the [file reader's scope](../native/README.md#what-is-proved-of-the-written-file).

**Instruction trace.** [overlap.py](overlap.py) uses the [emulator](../../arm64-evidence/atomics/linux.py)
from the image's entry through the return of `main`. It follows both threads
under one schedule and models Linux system calls. [holds.py](../../arm64-evidence/wc/relax/holds.py)
compares the image to the Mach-O, including the system call substitutions.
For all five calls to `upper`, `exchange` and `snapshot`, including their callees,
each visited instruction must match the linked word at its unslid address.
The trace checks arguments, return values and all accesses touching the three
objects in these calls. It also refuses any emulated guest store touching the
source from thread creation through the return of `main`.

The failed compare and swap (CAS) reads the old value. In this model it
makes no write and performs no release. The check matches the six words
of the [compare lowering](../../rattle/compiler/backend/aarch64/virtual/specs/Ordered.antt)
on both paths. The zero and nonzero expected values reach the same CAS.
Each snapshot must execute `dmb ish` immediately before `ldar`.
The two overlapping plain loads illustrate the two readers allowed by the
[overlap rule](../../rattle/compiler/backend/aarch64/proofs/apart/specs/Overlaps.antt).
That file's `both_run` example uses acquire loads. It does not prove this program.

**Controls.** Each change is made to a fresh copy of the image and linked
again. All four file checks must pass. Only the emulator runs altered code.
The trace must refuse a missing barrier, a missing branch, a CAS without
acquire and a store of four bytes overlapping the owner's load. No run here
measures weak memory reorderings, proves the source safe, or runs a proof
checker on the program. Other compiler versions can change the register choices.

## Recorded run on 1 January 2027

```text
macOS 27.3 (26C62), Apple M2 Max baseline 5682cfff3f6e0c4182c35f7bc048be98712c1c17
source SHA256 2b89c33c31f1bb34a471d1192abafefb6c2116c22ecc8225a9b00a38739b3591
image SHA256 942e21823b19a3070590db47f3d7fa94f22ed037d0b9cfc1e915737e0d246127
Mach-O SHA256 930ed746ffabd75178fab35149a8702590ae9b8d01bd1c3cb11e06f9cdcbaeea
64484 code words checked, 24 system calls redirected
hardware stdout
5 5 1234605616436508552
105 9 1234605616436508552 287454020
emulator seed 109, thread 2 reads source+4 (4 bytes), thread 1 reads source (8 bytes)
thread 1 compares 0, reads 5 without a write, then compares 5 and writes 9
0x100054554 b9400029 ldr w9,[x1]
0x1000545c4 f9400029 ldr x9,[x1]
0x10002e91c 2a0903f0 mov w16,w9
0x10002e920 b4000030 cbz x16,+4
0x10002e924 88f0fc02 casal w16,w2,[x0]
0x10002e928 2a0903f1 mov w17,w9
0x10002e92c eb11021f cmp x16,x17
0x10002e930 aa1003e9 mov x9,x16
0x100054618 f9000009 str x9,[x0]
0x10002e6b8 d5033bbf dmb ish
0x10002e6bc 88dffc09 ldar w9,[x0]
refused dmb ish at 0x10002e6b8 replaced by d503201f, same output
refused cbz x16,+4 at 0x10002e920 replaced by d503201f, same output
refused casal w16,w2,[x0] at 0x10002e924 replaced by 88b0fc02, same output
refused ldr w9,[x1] at 0x100054554 replaced by b9000029, different output
PASS overlap (finite observation, no executable proof)
```
