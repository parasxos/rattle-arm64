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
