# Repeat concurrent library programs

The library's own test programs that start threads, open sockets, wait for
signals or wake tasks run 100 times each, four at once. Each program's first
failure then runs again alone. It is a finite test. **No proof covers these
executables.**

```sh
python3 -B macos/stress/build.py /path/to/rattle-host "$PWD/stress-programs"
python3 -B macos/stress/stress.py stress-programs/macos --seed 25 --output stress.json
```

`build.py` needs Apple Silicon, the Xcode command line tools, rustc and a
trusted hosted compiler of this checkout's library, or the compiler's own
library sources in `--library`. It links with this checkout's Mac runtime. The
ELF files in `stress-programs/linux` run on ARM64 Linux with the same command
and Python 3.9 or later.

## The programs

| Programs | Generators | What a run has to give |
| --- | --- | --- |
| 58 of `rattle/tests` | Quick, O3 | The exit status and the output that upstream's `BUILD.bazel` names |
| [guest.rs](guest.rs) | Quick, O3, baseline | The lines that [expected.py](expected.py) works out for the seed |
| [signals.rt](signals.rt) | Quick, O3, baseline | The name of each signal that was sent, in order |

[programs.py](programs.py) takes every program of `library` and `programs` there
that needs only `std` and names a thread, a socket, `Signals` or a `Waker` in its
code, so none is picked by hand. `guest.rs` has a bounded queue, a ring of turns,
readers and a barrier, channels, parking, short threads, tasks on several
threads, TCP, UDP, Unix sockets and a pipe. The seed gives the number of threads,
the sizes and the data.

Three upstream programs ask for what only Linux has. On a Mac they have to repeat
the answers in [mac.json](mac.json), which also says why they differ.

## How it runs

* `--seed` gives the order of all runs and the seed of each run of our two
  programs. The report has both. Upstream's programs take no seed, so for them it
  only decides what runs beside them.
* Each process has 300 seconds. That is far more than any needs, so that a busy
  machine doesn't count as a failure. One that doesn't end is stopped, and the
  report keeps its processor time and what each of its threads waited for.
* A failure keeps its output. The first one of each program runs 20 times more
  with the same seed while no other program of the check runs.

## What it found

**An empty receive didn't wait, now fixed.** `library/net/empty` failed in some
of its runs. With no room in the buffer Linux still waits for a datagram and uses
it up. macOS returns 0 at once if none has arrived, and the next receive then got
the wrong one. [net.h](../../rattle/compiler/backend/aarch64/macos/net.h) now
receives into a spare byte, and `test-net.c` beside it checks this. A program
that was linked with an older runtime has to be linked again.

**A fault of macOS 27.3 that stays.** One of 300 runs of `guest.rs` hung. A
`read` from a Unix stream sometimes sleeps on after the other end's `shutdown`,
though every byte arrived and another `recv` sees the end at once.
[lost-end.c](lost-end.c) shows it without Rattle:

```sh
cc macos/stress/lost-end.c -o lost-end && ./lost-end 45
```

In C it came about once in 2,800 to 28,000 rounds. It needs only one reader and one
`shutdown`. It wasn't seen when the reader called `poll` before each `read`
(227,141 rounds), or with `close` in place of `shutdown` (471,996 rounds). So a run
of `guest.rs` can hang on a Mac without a fault of Rattle's. The report then shows
one thread in `read` and no processor time. The Mac runtime doesn't work around it,
since that would cost every read another system call.

