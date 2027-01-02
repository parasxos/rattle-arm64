# A choice of atomics: ARMv8.1 or ARMv8.0

The compiler writes the ARMv8.1 atomics (`swp`, `ldadd`, `cas`), so its programs don't start on an
ARMv8.0 processor such as a Cortex-A53. `build.py` takes the choice:

```sh
python3 -B linux-arm64/atomics/build.py --kit KIT --unproved app.rt -o app --atomics llsc
```

`--atomics lse`, the default, is the compiler's output byte for byte. `--atomics llsc` replaces each
atomic of the finished program by a branch to a routine with a load-exclusive and store-exclusive
loop. It works for both targets (`--target aarch64-linux`, the default, and `aarch64-macos`), for 8,
16, 32 and 64 bits, which are all the widths that the language has. An atomic that both acquires and
releases gets `dmb ish` after its loop, since a `SeqCst` fence is such an atomic. `KIT` is the
installed Mac package's folder.

**`llsc` is an unproved build mode.** The processor model has no exclusive instructions, so no
theorem covers the program, and the tool refuses `llsc` without `--unproved`. No proof, model,
theorem statement or compiler output is changed.

## The check

```sh
python3 -B linux-arm64/atomics/check.py --kit KIT --container NAME
```

On an Apple Silicon Mac with a running ARM64 Linux container that has `qemu-aarch64-static`. It
builds hello, files, contended atomics, thread-local storage and loopback TCP at two levels, and
compares their output in `lse`, `llsc`, and `llsc` under `qemu-aarch64-static -cpu cortex-a53`. It
has every instruction of the portable programs assembled again with `-march=armv8-a`, which refuses
any later one. Its controls: the `lse` build dies on the Cortex-A53, one atomic left in place is
found, plain stores instead of exclusive ones lose updates, a constant that looks like an atomic and
a wrong choice are refused. `record.json` has the CPU configuration and the instruction counts of the
last run. Takes some minutes, or half an hour on a busy Mac.

A stop between `ldxr` and `stxr` takes the reservation away. No handler can run in a Rattle program, so
the check stops and continues a contended `llsc` program from outside, at least 300 times, natively
and on the Cortex-A53, and then reads its counters.

The routines are also run beside the instructions they replace, by [operands.py](operands.py): `swp`,
`ldadd` and `cas`, each width and order, with no overlap, `rs` = `rt`, `rn` = `rt`, `rn` = `rs`, `rn` =
`sp`, `rt` = 31, `rs` = 31, and x8 to x15 as operands. Every register, the flags, `sp` and memory have
to be the same. The built programs themselves have only some of these overlaps; `record.json` counts
them. A `cas` that forgets to zero-extend a byte is caught there.

## The measurement

```sh
python3 -B linux-arm64/atomics/bench.py --kit KIT --container NAME --record times.json
```

Eight threads add 2,000,000 times in all to one counter, on macOS and in the Linux container, in both
modes in turn. The record has every time, the load at each run and the processors.

[times.json](times.json) has two rounds of nine runs each, with kit 0.4.3 on an Apple M2 Max
(Mac14,5, 12 processors, macOS 27.3). The Linux programs ran in a virtual machine on that Mac
(kernel 7.0.14-linuxkit, 12 processors, which `lscpu` doesn't name). Times are in milliseconds for
2,000,000 `SeqCst` additions, and every run ended with the counter at 2,000,000.

| Program | Round 1 median (least to most) | Round 2 median (least to most) |
|---|---|---|
| macOS, `lse` | 68.3 (64.7 to 115.6) | 66.3 (65.3 to 71.3) |
| macOS, `llsc` | 28.9 (18.7 to 47.2) | 34.1 (18.1 to 51.1) |
| Linux, `lse` | 66.8 (65.1 to 84.4) | 66.6 (65.0 to 76.7) |
| Linux, `llsc` | 41.9 (19.3 to 48.5) | 43.1 (22.6 to 47.1) |
| Load on the Mac (1-minute average) | 6.8 to 7.0 | 8.9 to 9.0 |

No median moved between the rounds by more than its spread. The `llsc` times are widely spread, so
the ratio between the modes is rough. The load counts the builds just before each round and the
benchmark's own eight threads, so it is not a measure of other work. The timing ran at nice 10.

This is one machine, Linux on it is a virtual machine, and one kind of contention. It shows nothing
about other processors, or that the loops are faster in general.

## Limits

- The emulation is QEMU's user mode: a real ARMv8.0 processor was not used, and QEMU's exclusive
  pair is not a processor's. Passing runs are tests, not proofs, and show nothing of memory order.
- Instructions are the words that branches, calls and jump tables reach from each function's start.
  A word elsewhere in a function that looks like an atomic stops the build.
- In a Linux file the routines go into the unused end of the code segment. If that is full, they go
  after the read-only data, whose segment is then executable. If both are full, the build stops.
- A routine keeps up to 64 bytes below `sp` while it runs.
- Only `swp`, `ldadd` and `cas` are rewritten, which are what the compiler writes. Another one
  stops the build.
- On a Mac the runtime is compiled for ARMv8.0 too, and `otool` shows no LSE instruction in the
  linked file, Clang's members included. `libSystem` is Apple's, and every Apple Silicon Mac has the
  ARMv8.1 atomics, so there the mode only exercises the loops.
- The program's image holds tables between its functions. A few of their words read like atomics in a
  disassembly. They are data, which the rewrite leaves as it is.
- `--library` images, archives, shared libraries and programs with C objects were not tried.
