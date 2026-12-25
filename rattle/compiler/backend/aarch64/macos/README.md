# Programs that run on macOS

`build` and `link` with `--target aarch64-macos` write assembly, not an executable. A Mac makes the executable of
it with Apple's assembler and linker:

    rattle build --unproved --target aarch64-macos ... --output cat.s ...
    compiler/backend/aarch64/macos/link.sh cat.s cat

The assembly is the `aarch64-linux` executable's image, with each `svc` turned into a branch to a stub
(`compiler/cli/src/macos.rt`). `gate.s` keeps the registers as Linux does, and `shim.c` answers the calls with
`libSystem`'s. The code generators, the linker and the output for Linux and x86-64 are as they were.

**No theorem covers the Mac file.** The final theorem speaks of a Linux executable and a Linux process.
Trusted: `macos.rt`, `shim.c`, `gate.s`, Apple's assembler, linker and ad-hoc signature, dyld, `libSystem`, XNU,
libpthread's layout of thread slots (`TPIDRRO_EL0`, which each thread checks), and that `x16` and `x17` hold
nothing at any `svc`.

## What runs

The shim answers `read`, `write`, `pwritev2` as a report uses it, `mmap`, `mremap` (a copy), `munmap`, `madvise`, `sysinfo`,
`getrlimit`, the start code's two signal calls, `clone` as `spawn` makes it, `futex` wait and wake, `sched_yield`,
`clock_gettime` (real and monotonic), `exit` and `exit_group`. At any other call the program stops with its
number and status 125. So files, processes, signals and C code don't work, nor does the compiler itself.
`munmap` gives back only whole pages of 16 KiB, so a few KiB stay mapped at the edges of a thread's stack.

`compare.sh` compares a program with its Linux run on 20 inputs and checks that it catches a planted fault.
`tool.rt` is `macos.rt` as a program of its own, for that script: copy the two files into one folder and build
`tool.rt` for `aarch64-linux`.
