# Darwin processes, clocks and signals

These results come from single threaded Apple Silicon programs that declare
libSystem functions in Rattle. A native C program checks the same cases
with the Mac SDK. The results below were observed on macOS 27.3.

| Operation | Observed result |
| --- | --- |
| `posix_spawn` with no attributes or file actions | A second copy of the executable receives the supplied environment. It reads a value containing a space and an equals sign, sees no parent marker and inherits blocked `SIGUSR1`. |
| `waitpid` for that PID | The child exits with 42 after all three checks. The parent restores its original signal mask. Waiting again for a reaped child returns `ECHILD` (10). |
| `clock_gettime(CLOCK_MONOTONIC)` | Successive reads stay ordered and advance by at least 20 ms across a 20 ms sleep. Clock ID 999 returns `EINVAL` (22). |
| `nanosleep` | A periodic `SIGALRM` interrupts a two second sleep with `EINTR` (4). The remaining duration is positive and shorter than two seconds. A nanosecond field of one billion gives `EINVAL`. |
| `getentropy` | Two 256 byte reads succeed, differ and leave the following byte intact. A 257 byte request fails with `EINVAL`. This checks the call boundary only. It cannot establish randomness quality. |
| `sigprocmask`, `sigpending`, `sigwait` | A forked child blocks and raises `SIGUSR1` (30), observes it pending and consumes it. The same signal terminates an unblocked child. Invalid mask operation 99 and signal 99 give `EINVAL`. |

## Which interface to use

The standard library has no portable child launcher. The test declares
`posix_spawn` directly and passes an executable path and explicit argument
and environment arrays. It does no shell expansion or PATH search. The
separate experimental Darwin spawn extension inherits the environment
and clears the child's signal mask. Its behaviour differs from this call.

A declared C function cannot take a Rattle callback. The alarm handler
lives in a linked C object. These declarations require Apple's linker,
one thread and the baseline build. They do not support `-O3`. The C
contracts are assumptions. No proof covers this executable.

The Linux compatibility layer uses Linux error and signal numbers. Its
clock call handles realtime and monotonic clocks, and its `getrandom`
returns at most 256 bytes per call. Its signal support is limited to the
startup probes and the subscription and blocking operations used by
`std::signal`. General Linux signal handlers, arbitrary `signalfd`
operations and full signal mask management are unsupported there.

From the source checkout, run the comparison with an installed kit.

```sh
python3 -B macos/darwin-clocks/check.py "$(brew --prefix rattle-arm64)/libexec"
```
