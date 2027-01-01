# A scoped job from allocation to join

On Apple Silicon with the Homebrew 0.4.2 kit, run from the checkout root

```sh
python3 -B macos/observe/handoff.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

A sparse checkout needs `arm64-evidence/atomics` for `linux.py` and `a64.py`.

[handoff.py](handoff.py) builds [overlap.rt](overlap.rt) once with the
unproved baseline compiler and links it with `rattle-native --checked`.
It runs the original Mach-O on the Mac and replays its guest image with
[the emulator](../../arm64-evidence/atomics/linux.py). The two runs share
code and data layout. Their addresses on the heap and their schedules are
independent.

## What was observed on the Mac

* [barriers.py](barriers.py) resolves the import of `pthread_create` and
  finds its full barrier. The linked call windows match
  [RuntimeWords.antt](../../rattle/compiler/backend/aarch64/proofs/apart/specs/RuntimeWords.antt)
  with the branch displacements masked.
* The [probe](handoff.c) interposes on libSystem calls by this executable.
  Before creation and at the child's successful `pthread_setspecific` it
  reads the same frame address, clone flags, guest stack, job pointer,
  entry descriptor and its relocated target, continuation, page size and
  system call number. It also sees the same six words of the allocated job,
  the same source value and a zero completion flag. It records the call's
  return address, callback and the identities of the pthreads that adopt
  the frame and request a wake. It never reads the flag at wake, when it
  may be free.
* The callback passed to `pthread_create` calls the routine containing
  the observed `pthread_setspecific`, then calls `_rat_resume`. Replaying
  that linked assembly with the sampled fields gives X0 zero, the requested
  SP, job and entry descriptor in X4 and X5, and the continuation just past
  the patched clone. The replay now follows each linked instruction from
  there through the indirect call, using the target sampled eight bytes
  before the descriptor. Code addresses are normalized to the file.
  Unsampled frame slots are zero in this replay. The actual register state
  after resume was not sampled.
* The executable exits with status zero and prints the two expected lines.
  Completion here means the [joiner](../../rattle/library/std/src/thread.rt)
  receives the result. A detached pthread need not have exited by that point.

## What was checked in the guest replay

[holds.py](../../arm64-evidence/wc/relax/holds.py) compares the image with
the Mach-O, including the system call substitutions. The emulator models
Linux system calls and uses seed 109. It follows the child from the clone
continuation into [scoped::run](../../rattle/library/std/src/thread/scoped.rt)
with the job in X0. Each word in that path and each access supplied to
the kernel must match the linked guest code at its unslid address.

The extractor records returns from `global::extern-allocate` and calls to
`global::extern-deallocate`. The job, flag and result occupy three disjoint
allocations. The check counts every guest instruction access overlapping
each block between those boundaries, including accesses of other widths.
It ties the job's source pointer to the worker and the two other pointers
to the joiner's arguments. It checks the initial zero and the child's wake.

The script supplies these events to [Handoff.core.antt](Handoff.core.antt)
and checks eight closed claims with the installed `antt-core --kernel new`
and native naturals. The kernel checks the following facts about those inputs.

* For each of six eight byte words in the job, the parent writes it after
  allocation and before clone. The runtime barrier word is DMB ISH. After
  the child's first step and before it frees the job, the child reads
  the same address, width and value. The copy instructions are two STP/LDP
  pairs and two STR/LDR copies.
* The child writes the same four byte result twice, then uses one SWPAL
  to read zero and write one to the completion flag. The parent reads
  one from that flag with LDAR, then reads the same result twice. The
  checker requires both stores and both loads emitted by the copy routine.

## How the samples and replay meet

`Job.handoff` takes all six transfers and `Job.join` as premises. The kernel
checks that the two samples match and that the observed return is just
past the resolved `pthread_create` call. The callback must equal X2 computed
from the linked instructions between DMB and that call. The continuation,
descriptor and target must match the replay. The linked path from the
adopted frame must reach that target with the sampled job in X0.

The job, completion flag and result must have the same offsets from the
claim pointer in both runs. The source must have the same offset from the
scope counter. This compares all six job words while allowing the heap and
parent stack to move independently. These offsets are specific to this run.
The model requires the flag's initialization and result allocation before
job allocation, the first result store after job free, the replayed wake
after publication and both final frees after the last result read.

The pthread that adopted the frame must request the four byte wake on the
flag in that job. The high half of the source must equal the result in
the replay and the last number printed on the Mac. The wake and stdout
are separate observations. A wake does not show that the joiner slept.

**Controls.** Move the result pointer in both recorded samples by four
bytes and recompute the offsets. The samples still agree with each other.
The seven replay claims stay identical, but the kernel must refuse
`Job.handoff`. This changes only the inputs to the checker.

Separately, clear only the release bit of SWPAL, producing SWPA, and
link a fresh Mach-O. Only the emulator runs this change. The file check
passes and the same output, accesses, positions and values recur.
The kernel must refuse the unchanged witness for `Job.join` at the
altered instruction. A timeout or parse failure cannot pass either control.

## What remains trusted or open

The probe and Python extraction, including the instruction emulator,
are trusted. The probe can change timing. The OS supplies pthread creation,
visibility of initialization at start and scheduling. There is no progress
claim. Allocation and free events and the interior loads and stores are
from the guest replay alone. It uses one memory and checks one order. No proof
connects that order to a native execution under weak memory.

The [launch](../../rattle/compiler/backend/aarch64/proofs/apart/specs/Launch.antt)
and [publication](../../rattle/compiler/backend/aarch64/proofs/apart/specs/Published.antt)
lemmas concern an allowed execution of abstract events. This check constructs
neither `IsAllowed` nor the OS request store and first acquire that
`starts_from` uses. The real completion uses a swap and two writes of the
result, so the store and unique write premises of `reads_the_word` do not
apply directly. The finite claims cover this allocated job and its result.
They establish no general allocator, page reuse or executable theorem.

## Recorded run on 1 January 2027

```text
macOS 27.3 (26C62), Apple M2 Max baseline 5682cfff3f6e0c4182c35f7bc048be98712c1c17
overlap.rt SHA256 2b89c33c31f1bb34a471d1192abafefb6c2116c22ecc8225a9b00a38739b3591
image.elf SHA256 942e21823b19a3070590db47f3d7fa94f22ed037d0b9cfc1e915737e0d246127
overlap SHA256 930ed746ffabd75178fab35149a8702590ae9b8d01bd1c3cb11e06f9cdcbaeea
runtime barrier 0x100003f8c before pthread_create 0x100003fa4
native pthread_create at 0x100003fa4, callback 0x1000052f0
linked resume 0x10000559c through 0x100055e34 to scoped::run 0x1000514a0
hardware stdout
5 5 1234605616436508552
105 9 1234605616436508552 287454020
seed 109, result published at 0x100051864, acquired at 0x100047690
kernel accepted six transferred words, Job.join and Job.handoff without axioms
kernel refused Job.handoff (TypeMismatch) with both native result pointers shifted
kernel refused Job.join (IndexMismatch) without the release, same replay output
PASS handoff (finite evidence, no scheduler or executable theorem)
```
