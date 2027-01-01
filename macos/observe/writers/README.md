# Two writers on one stderr pipe

Run on Apple Silicon from the checkout root with the 0.4.2 kit.

```sh
python3 -B macos/observe/writers/check.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

[main.rt](main.rt) starts one scoped worker. The parent writes `AB`, the worker
writes `CD`, both to fd 2. Each retries the remaining byte after a short
reply. On EOF the worker returns 74. The parent writes that byte (`J`) after
join and exits with status 0. With one byte on stdin the worker panics
instead. Its default hook writes `panicked: worker\n` before SIGILL.
The parent can lose its remaining bytes when the process dies.

## What the kernel checks

[Writers.core.antt](Writers.core.antt) has two descriptions of the output.

* `Run` relates a log to a stream. Each write names the actor, descriptor,
  whole pending request and actual positive reply. One successful prefix
  enters the pipe together. Its exact suffix becomes that actor's next
  request. The other actor may run between any two calls. There is no
  message lock, including on the panic path.
* `Stream` forgets call boundaries. Normal output interleaves the two
  messages in their respective orders and appends `J`. On panic it interleaves
  a prefix of the parent message with the worker message followed by its
  diagnostic. There is no successful join on this path.

`reconcile` proves by induction that every run gives such a stream.
`realize` proves the converse for a live worker, constructing a log with
single byte successes. This quantifies over finite messages, diagnostics
and shuffles. Bigger successful writes constrain the stream further when
their boundaries are known. `early` rules out a join while any worker bytes
remain. `forbidden` proves the stream `ABJCD` impossible on normal completion
even without the log.

The synchronization assumption is that successful join receives the result
published after the worker's writes. The worker's thread exit request can
come before join, between join and `J`, after `J`, or be preempted by process
exit. See [the scoped worker](../../../rattle/library/std/src/thread/scoped.rt)
and [the separate handoff check](../handoff.md). The latter checks publication
and acquisition in a replay of another program. Its measured addresses and
order are specific to that job. We assume join semantics here. A wake is
insufficient evidence that a join returned.

## What ran on the Mac

[check.py](check.py) builds the unproved baseline executable, verifies its
signature and runs it with [probe.c](probe.c) interposed at libSystem.
The probe serializes the underlying calls and their log records with a
mutex. Stdout carries the log separately from the captured stderr pipe.
Main and nonmain pthreads identify the two writers. `pthread_exit` and
`_exit` records mark calls at that boundary, before entering libSystem.
The process wait result independently supplies status or signal. Join
is inferred from the source and the parent's one byte request for `J`.
The extractor places it immediately before that write. Its exact time
relative to a preceding thread exit request is unknown.

One run leaves order and sizes to the host. For the other eight, the probe
waits on a condition variable for each chosen writer, passes a shorter count
to the real write, and returns its actual result. It admits the worker exit
request at `E` or holds it until process death. The kernel checks a separate
`Run` witness and its `Stream` consequence against each extracted log and
the independently captured bytes.

On 1 January 2027, macOS 27.3 (26C62), Apple M2 Max, kit source
`5682cfff3f6e0c4182c35f7bc048be98712c1c17`, the executable SHA256 was
`68e51eec173e71ba55ff4f7c63d8c67b5deb1b96cedf95a64ef939c06519bd24`.

| Trials | Observed stderr | Process |
| --- | --- | --- |
| Free order, full writes in this run | `ABCDJ` | 0 |
| Both pairs split, all six orders | `ABCDJ`, `ACBDJ`, `ACDBJ`, `CABDJ`, `CADBJ`, `CDABJ` | 0 |
| Panic split after ten bytes | `CDpanicked: ABworker\n` | SIGILL |
| Parent retry held during panic | `ACDpanicked: worker\n` | SIGILL |

`antt-core --kernel new` with native naturals accepted all nine traces and
the four theorem roots without axioms. With unchanged witnesses it refused
five controls at `Control.run` with `IndexMismatch`. These moved join ahead
of `CD` without changing stderr, replaced a short reply by a full one,
moved thread exit ahead of a retry, dropped the diagnostic newline and
changed the exit status.

The probe changes timing and forces short replies. There is no claim of
native scheduler coverage, progress, zero or error replies, arbitrary pipe
atomicity, or correctness of the executable. The program and panic hook,
Darwin, the probe and extraction, the checker and native naturals are
trusted for the connection from a native observation to the abstract model.
