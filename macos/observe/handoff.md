# A scoped job from allocation to join

On Apple Silicon with Xcode's LLDB and the Homebrew 0.4.2 kit, run from
the checkout root

```sh
python3 -B macos/observe/handoff.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

A sparse checkout needs `arm64-evidence/atomics` for `linux.py` and `a64.py`.

[handoff.py](handoff.py) builds [overlap.rt](overlap.rt) once with the
unproved baseline compiler and links it with `rattle-native --checked`.
One run of the uninstrumented Mach-O checks exit status and stdout.
A second run under LLDB supplies **all** the native observations below.
The [emulator](../../arm64-evidence/atomics/linux.py) independently replays
the guest image. The three runs share code and data layout. Their heap
addresses, stacks and clocks are separate.

## A controlled schedule on the Mac

The [LLDB callbacks](handoff_lldb.py) set breakpoints by file address
in the linked program. When both threads reached the shared copy loop
together, LLDB sometimes missed a callback. The check rejects an incomplete
handoff. To collect one complete example it holds the parent at the clone
continuation until the child reaches its first guest wake request. If the
child gets there first the parent can continue. The script checks the wake
address and sees the request before the parent enters `wait_for`. It adds
no guest synchronization instruction. Debugger stops change timing and
can affect visibility. The uninstrumented run supplies no register evidence.

### Launch

[barriers.py](barriers.py) resolves the import of `pthread_create` and finds
its full barrier. The linked call windows match
[RuntimeWords.antt](../../rattle/compiler/backend/aarch64/proofs/apart/specs/RuntimeWords.antt)
with the branch displacements masked. LLDB samples immediately after
DMB ISH and at the call. X2 must be the callback computed from the linked
instructions between the barrier and call. X3 must be the child's frame.

The [probe](handoff.c) interposes on libSystem calls by this executable.
Before creation and at the child's successful `pthread_setspecific` it
reads the same frame address, clone flags, guest stack, job pointer,
entry descriptor and relocated target, continuation, page size and system
call number. It also sees the same six words of the allocated job,
the same source value and a zero completion flag. The Darwin thread ID
at adoption and wake must be the one LLDB sees in the child. The probe
never reads the flag at wake, when it may be free.

The linked callback calls the routine containing `pthread_setspecific`,
then calls `_rat_resume`. Replaying this assembly with the sampled fields
and zero placeholders for unsampled slots reaches the clone continuation,
then the indirect call to [scoped::run](../../rattle/library/std/src/thread/scoped.rt).
LLDB independently checks X0 at the callback and resume, then X0 zero,
the requested SP, job and relocated descriptor in X4 and X5 at the child's
continuation. It sees the same job in X0 at the worker's entry.

### Allocations and completion

The debugger records arguments at `global::extern-allocate` and
`global::extern-deallocate`. At the allocator's return site it checks
the calling thread and stack, X9 zero and the pointer in X2 matching X0.
The 48 byte job and the two four byte blocks for completion and result
are disjoint. The child frees the job. The parent frees the other two.

The replay identifies the copy sites in the linked image. Native samples
after the two LDP/STP pairs and after each tail LDR/STR give the job
addresses and values in X0, X1, X9, X3, X16 and X17 before the pointers
advance. Four words share a sample for the paired instructions. The
child's and parent's four byte result copies use the same code. The
check follows each pointer increment and takes the second address at
length minus four. It uses X9 and X3 for the two values.

The child passes one in X1 to the checked `mov x9,x1` before SWPAL.
Immediately after the swap, X9 holds the old zero. The same X0 points
to the completion flag at both stops. At the wake request the child has
the same flag in X0, operation 129 in X1 and call 98 in X8. LLDB sees
that flag and result at `wait_for`, and the parent's LDAR returns one.
The [joiner](../../rattle/library/std/src/thread.rt) receives the result.
A wake does not show that the joiner slept, and the detached pthread need
not have exited yet.

## What the kernel checks

[holds.py](../../arm64-evidence/wc/relax/holds.py) compares the image with
the Mach-O, including the system call substitutions. The guest replay
models Linux system calls with seed 109. Only this replay counts every
access overlapping each allocation between return and free, including
accesses of other widths. The native projection uses selected registers
and the linked opcodes at those same sites.

The installed `antt-core --kernel new` with native naturals checks 17
closed claims from [Handoff.core.antt](Handoff.core.antt). Positions
count guest instructions in the replay and debugger samples on the Mac.

* In each projection six transfers check the parent writes after allocation
  and before launch, the DMB ISH word, and child reads of the same words
  at the same addresses after startup and before deallocation.
* Each join checks both stores of the result, the two halves of one SWPAL
  reading zero and writing one, LDAR reading one, and both loads of the
  same result, in that order.
* Each handoff uses its six transfers and join. The flag starts at zero
  and the result is allocated before the job. The job is freed before the
  first result store, the child requests the wake after the swap and both
  final frees follow the last result read. The job, flag and result share
  offsets from the claim pointer across runs. The source has the same
  offset from the scope counter. Its upper half equals the result and
  the final number printed on the Mac.
* `Job.matched` takes both handoffs. They must share the linked launch
  sites and worker, source value, actual pair of frame samples and native
  receipt. The native transfer's job pointer must equal the argument
  restored from that frame. Each handoff keeps its own allocation times.

## Controls

1. Shift both frame addresses by 16 in only the native proof. The two
   handoffs remain individually valid. The kernel refuses `Job.matched`.
2. Shift both native result stores and both loads by four bytes. They
   still agree. The native join passes but `Native.handoff` fails.
3. Shift the result pointer in both frame samples. The seven replay
   premises are unchanged. The kernel refuses `Job.handoff`.
4. Clear only the release bit of SWPAL to produce SWPA, then link a
   fresh Mach-O. Only the emulator runs this change. The file check
   passes with identical replay output, accesses, positions and values.
   The kernel refuses `Job.join`. It also refuses `Native.join` when
   the original register samples are attributed to the altered instruction.

A timeout or parse failure cannot pass a control.

## What remains trusted or open

The probes, Python extraction and emulator are trusted. A register sample
after a straight line copy is evidence for its operands under the linked
instruction semantics. The samples give neither an exhaustive native
access log nor a hardware reads-from relation. The OS supplies pthread
creation, visibility of initialization at start and scheduling. There is
no progress claim.

The [launch](../../rattle/compiler/backend/aarch64/proofs/apart/specs/Launch.antt)
and [publication](../../rattle/compiler/backend/aarch64/proofs/apart/specs/Published.antt)
lemmas concern an allowed execution of abstract events. This check constructs
neither `IsAllowed` nor the OS request store and first acquire that
`starts_from` uses. The real completion uses a swap and two writes of the
result, so the store and unique write premises of `reads_the_word` do not
apply directly. The finite claims cover one job. They establish no general
allocator, page reuse, weak memory or executable theorem.

## Recorded run on 1 January 2027

```text
macOS 27.3 (26C62), Apple M2 Max baseline 5682cfff3f6e0c4182c35f7bc048be98712c1c17
overlap.rt SHA256 2b89c33c31f1bb34a471d1192abafefb6c2116c22ecc8225a9b00a38739b3591
image.elf SHA256 942e21823b19a3070590db47f3d7fa94f22ed037d0b9cfc1e915737e0d246127
overlap SHA256 930ed746ffabd75178fab35149a8702590ae9b8d01bd1c3cb11e06f9cdcbaeea
runtime barrier 0x100003f8c before pthread_create 0x100003fa4
uninstrumented Mach-O exited 0 with expected stdout
native pthread_create at 0x100003fa4, callback 0x1000052f0
linked resume 0x10000559c through 0x100055e34 to scoped::run 0x1000514a0
hardware stdout
5 5 1234605616436508552
105 9 1234605616436508552 287454020
LLDB matched the restored child and three allocations, child wake before wait_for
native result stores 287454020, 287454020, SWPAL 0 to 1, LDAR 1, result loads 287454020, 287454020
seed 109, result published at 0x100051864, acquired at 0x100047690
kernel accepted 17 claims for the replay and native handoff without axioms
kernel refused Job.matched (TypeMismatch) with different frames in the two proofs
kernel refused Native.handoff (TypeMismatch) with only the native result accesses shifted
kernel refused Job.handoff (TypeMismatch) with both native result pointers shifted
kernel refused Job.join (IndexMismatch) without the release, same replay output
kernel refused Native.join (IndexMismatch) with original native samples attributed to SWPA
PASS handoff (finite evidence, no scheduler or executable theorem)
```
