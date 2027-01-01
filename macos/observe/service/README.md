# Safety at any cut of a UDP relay

Run on Apple Silicon from the checkout root with the 0.4.2 kit and its packed
library proofs.

```sh
python3 -B macos/observe/service/check.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

[main.rt](main.rt) receives datagrams on fd 0 with a two byte buffer. It
writes each returned payload to fd 1 before asking for the next. If a
two byte write accepts one byte, the next request offers just the second
byte. An empty datagram requests shutdown with status 0. A receive error
ends with 1. A write error or zero progress ends with 2.

## The checked statement

[Service.core.antt](Service.core.antt) projects the calls to the receive
descriptor, capacity, flags and returned payload, each write descriptor,
request and result, errors and exit status. It separates requests from
replies. A history may stop at either, before the next request, or at exit.
It needs no future successful call.

For every finite `Run`, `safety` proves by induction that concatenating
the bytes accepted by stdout with the exact outstanding suffix gives
all payload bytes returned by receives, in order. The suffix has at most
two bytes. The input projection reads only packet replies. The output
index grows only on positive write replies. The short write case moves
the first byte into the output and retains the second. An error commits
no bytes. A failed write freezes the suffix even at exit.

`prefixes` proves by a second induction that cutting back a run any
number of events gives a run and that same invariant at the cut.
`drained` specializes it to equality at clean exit. `unwritten` accounts
for the exact missing payload on a failed write. No constructor permits
another event after exit. A receive of `AB` from `ABX` owes only `AB`.
The claim starts at receipt and says nothing about UDP delivery or order
before receipt.

## What progress would require

Safety uses no fairness premise. For progress the runnable relay must
eventually get CPU time, every outstanding call must eventually return,
and the host must act on the exit request. A blocking receiver needs
incoming traffic or an error. A blocked writer may need the consumer to
drain the pipe. Scheduling alone gives neither. For successful forwarding,
each nonempty write must accept at least one byte, so a received payload
needs at most two such replies. Clean shutdown also requires a zero length
datagram to be **received** after finitely many successful rounds, with
no earlier errors. Sending it does not ensure receipt. These are additional
premises, with no liveness theorem or deadline.

## Native checks and scope

[check.py](check.py) requires a fresh application MIR verdict, the
[recorded build](record.json) and a valid code signature. It gives the
program a connected, nonblocking loopback UDP socket. [probe.c](probe.c)
logs the executable's calls at libSystem on stderr. The checker compares
the exit request with the wait status and checks each log against the
separately collected stdout bytes in the kernel. Error labels in this log
are Darwin errno values. The relay uses only the sign of a failure.

On 1 January 2027, macOS 27.3 (26C62), Apple M2 Max, the signed baseline
SHA256 was `d7489361793698948c8b673897803d858aff273b9de733fd6f3231e5c7ca3380`.
The [receipt](receipt.json) records the release checker, static gate checks
and proof assumptions for that executable. [Install the local preview and
replay it](../../package/dev/PREVIEW.md#keep-the-udp-relay-and-its-receipt-together).

| Input and condition | Events | Output | Exit |
| --- | ---: | --- | ---: |
| `ABX`, `C`, `de`, empty | 15 | `ABCde` | 0 |
| Same, host writes capped at one byte | 19 | `ABCde` | 0 |
| Immediate empty datagram | 3 | empty | 0 |
| `AB`, then an empty queue, EAGAIN 35 | 7 | `AB` | 1 |
| `AB`, read only stdout, EBADF 9 | 5 | empty | 2 |
| `AB`, host write capped at zero | 5 | empty | 2 |

Every clean run left a further datagram `tail` in the socket. The two
caps change the count passed to the actual host write. The probe returns
the real result. The kernel accepted the four theorem roots and all six
runs and their byte equalities without axioms. It refused a duplicate
first byte on retry, output on write failure, a clean exit on receive
failure and exit without shutdown. Changing the transition rule itself
to retain the first byte broke the induction at `safety`.

The call shapes follow the [Mac I/O model](../../../rattle/compiler/backend/aarch64/proofs/refinement/macrun/README.md),
including [recvfrom](../../../rattle/compiler/backend/aarch64/proofs/refinement/macrun/specs/Lemmas/Receive.antt).
This is a separate protocol model. It omits addresses, memory copies,
startup and internal steps. It assumes serialized effects at reply,
a single writer and the stated call behavior. The [single receive
check](../../proofs/receive/README.md) concerns a different binary.
The connection to native execution trusts the probe, extraction, shim,
host behavior, checker and native naturals. The MIR verdict under the
ARM64 Linux model and these observations do not prove that every
execution of the Mach-O follows `Run`.
