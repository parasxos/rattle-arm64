# A threaded O3 Mach-O writing CDABJ

Run from the checkout root on Apple Silicon with the 0.4.2 kit, its packed
library proofs and LLDB.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/observe/threaded/check.py --kit "$kit"
```

[check.py](check.py) requires a fresh application MIR verdict, the first
strict whole-program O3 attempt, the [exact build record](record.json),
a checked native link and a valid signature. The Mach-O SHA256 is
`b7fbcdb222f7bb10edc31616d20d016675cecd41876c1fa7fea678d0f3186aaa`.
The [source](main.rt) must equal [the two writers](../writers/main.rt).
The verdict concerns MIR under the ARM64 Linux model. The kit explicitly
excludes the thread start in `app::main` from its process claim.

## One schedule

[LLDB](trace_lldb.py) runs the signed file with EOF on stdin. It holds
the parent on return from clone until the worker requests thread exit.
It records both returns, the job, frames, gate arguments, buffers, write
replies, result and flag accesses. Stderr and the process wait result are
collected separately. The thread exit request precedes the parent's
writes in this schedule. Other schedules are [allowed](../writers/README.md).

[Threaded.antt](Threaded.antt) executes windows of signed A64 words at
the observed slide. Starting at the clone request it follows the child's
indirect call, job copy, write of `CD`, result store, release and wake.
The parent sees the same flat memory. Its path writes `AB`, acquires the
flag and loads the result, writes that byte and returns via the thunk to
the exit stub. At the gates the proof checks the call number, frame, saved
X0 and continuation. For every observer the three writes and exit request
deliver `CDABJ` and 0.

[Match.core.antt](Match.core.antt) requires the same bytes and status in
this A64 result and the native log. The [writers proof](../writers/Writers.core.antt)
then gives the permitted stream from the log and captured stderr. On
1 January 2027 on an M2 Max with macOS 27.3, the native kernel accepted
`Threaded.live` and `Threaded.safe` without axioms. Substituting K for J
failed at `Threaded.observed` with `TypeMismatch`.

## Where the claim ends

In the observed gate sequence, plain
[MacStep](../../../rattle/compiler/backend/aarch64/proofs/refinement/macrun/specs/Trusted.antt)
first omits `read` (63, fd 0). With `MacIoStep`, the first omitted service
is the worker's private futex wake on the completion flag, call 98,
operation 129, at `0x100038c3c` before slide. The window reaches that
request. There is no proof of its implementation or reply.

The model assumes clone and full write replies, synthetic TLS lookup slots,
the sampled addresses, projected initial memory and visibility of the
worker's stores. It skips startup through clone setup, job deallocation,
wake handling, scope accounting, teardown, claim disposal, frees and
stream cleanup. It models their relevant effects by explicit state
transitions or preservation. The file reader, debugger, extraction,
native extensions, Darwin and the connection to hardware are trusted.

This is conditional safety of a finite execution with those cuts. It
constructs neither a complete Mac process chain nor a fair run. No
fairness is needed to check the finite result. Progress would require
scheduling both threads, visibility of stores and completion of the
required host calls. Fair scheduling alone cannot make a pipe drain.
There is no termination guarantee.
