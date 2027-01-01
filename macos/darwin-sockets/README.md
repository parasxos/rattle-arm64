# Sockets and pipes through Darwin's own calls

[main.rt](main.rt) declares `socket`, `bind`, `listen`, `accept`, `connect`, `getsockname`, `socketpair`, `pipe`,
`send`, `recv`, `read`, `write`, `close`, `unlink` and `__error` as [C functions](../declared/README.md), with
Apple's `sockaddr_in` and `sockaddr_un`. It sends bytes over TCP on 127.0.0.1, a local socket with a name, a pair
and a pipe, reads the end of a closed one, and gets `EADDRINUSE`, `ECONNREFUSED`, `ENOENT`, `ENOTSOCK`, `EBADF`
and `EPIPE`. It closes what it opens, and a new pipe gets the old one's numbers.

```sh
python3 -B macos/darwin-sockets/check.py PREFIX
```

The check is that of [files](../darwin-files/README.md): layouts and numbers against the SDK's headers, each
declared name followed to libSystem's function, and the output against [expected.txt](expected.txt). Run on
macOS 27.3, Apple M2 Max.

Limits: those of the files program. The bindings are a program's own, one thread, no `-O3`, contracts that
nothing checks, and no theorem. `EPIPE` comes back because the program starts with `SIGPIPE` ignored.

## When a Unix stream reader sleeps after shutdown

On macOS 27.3 a blocking read can stay asleep after the peer shuts down its
writer. [The C control](../repeat/lost-end.c) has one reader, one write and
one shutdown. [The Rattle example](half-close.rt) uses the same exchange
with a nonblocking reader. Both use unnamed socket pairs.

```sh
python3 -B macos/darwin-sockets/half-close.py "$(brew --prefix rattle-arm64)/libexec"
```

For a bounded read, set `set_nonblocking(true)` before the first read.
Wait for `EPOLLIN | EPOLLRDHUP` with the time left to one deadline. On the Mac,
[the port](../../rattle/compiler/backend/aarch64/macos/epoll.h) uses kqueue
for notifications and poll to check readiness. Read even when the wait times
out. Drain any queued bytes without waiting again past the deadline. Then
`WouldBlock` means timeout and zero bytes into a nonempty buffer means EOF.
The example checks a known, finite payload and gives each race two seconds.

The Rattle check leaves a socket idle for 20 ms, then wakes the reader with
a byte. A zero length read leaves that byte queued. After the half-close
the reader sees EOF and can still write back. A separate pair deliberately
has no registration, so the reads after timeout must find both the
pending data and EOF even if no notification arrives.

On 1 January 2027 on an M2 Max with macOS 27.3 and kit 0.4.2, the blocking C
reader still slept five seconds after shutdown at round 1,999 while a second
`recv` returned zero. C with poll completed 36,860 rounds. The Rattle program
passed all 2,816 races in 11 runs of 256. The runner reports the
known blocking stall if seen. It fails on a stall with poll, an unexpected
result or a process timeout.

This is a workaround in the example. The runtime and the
[original stress case](../repeat/README.md) are unchanged. These finite
runs establish no kernel fix. The Rattle build uses `--unproved`.
