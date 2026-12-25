# The compiler on AArch64

This folder holds what the compiler needs to run on AArch64 Linux and emit AArch64 code: an assembler, and twins of the x86-64 crates that emit or assume x86-64. MIR-level proofs are as they are on x86-64. The backend's own proof is carried over in parts: see "What is proved" and "What is open" below. No theorem covers an arm64 executable that the compiler's command line writes, and the compiler says so. For one program, `cat`, there is more, below. [REPRODUCE.md](REPRODUCE.md) has each claim with its command.

## Map of this folder

| Folder | What is in it |
|---|---|
| `assembler` | AArch64 instructions, their encoding and the linker's words |
| `build`, `plain` | the twins of `backend/build` and `codegen/plain` |
| `codegen` | AArch64's text of the specs and lemmas of `codegen` |
| `codegen_theorem_tests`, `linux_tests` | tests of the theorem's claim |
| `virtual` | x86-64's instructions, lowered to AArch64 |
| `baseline` | the code generator ([README](baseline/README.md)) |
| `link` | the linker's twin |
| `machine` | the constants of the target machine |
| `runtime` | the runtime's twin and its theory ([README](runtime/README.md)) |
| `macos` | what a Mac needs for `--target aarch64-macos` ([README](macos/README.md)); no theorem covers it |
| `tables`, `adapters`, `hosted` | the generic tables and the FFI ([tables](tables/README.md), [adapters](adapters/README.md), [hosted](hosted/README.md)) |
| `lower`, `quick`, `o3` | the dev and O3 generators and the lowering that they share ([LOWERING.md](LOWERING.md), [lower](lower/README.md), [o3](o3/README.md)) |
| `model` | the model of the processor, of Linux, and their tests against both ([tests](model/tests/README.md)) |
| `theory` | what joins the generator's proofs to the model, and the final theorem ([README](theory/final/README.md)) |
| `proofs` | the proofs as Bazel builds them ([README](proofs/README.md)) |

[TARGET.md](TARGET.md) is about `--target`, [BAZEL.md](BAZEL.md) about how Bazel swaps the twins.

## How to check the proofs

The proofs that are listed as passing and the test of the twin lists, from `rattle/`. Both need the compiler in `build/rattle` ([BUILDING.md](BUILDING.md)):

```sh
bazel test --define=a64_logic=on //compiler/backend/aarch64:proved
bazel test //compiler/backend/aarch64:twins_test
```

The tests against the processor and the kernel are in [`model/tests`](model/tests/README.md).

## How a twin replaces its crate

`overlay` lists, by folder, the x86-64 crates that an AArch64 build replaces, and each one's twin. With `RATTLE_BACKEND=aarch64`, `bootstrap/steps.sh` (`overlay`, `dependencies`, `crates`) gives the twin wherever the crate is named, once the twin's `BUILD.bazel` exists. A twin keeps its crate's name and every public item with the same signature, so the crates that use it compile unchanged. This makes the compiler emit code for the machine it runs on. `--target` doesn't pick the backend ([TARGET.md](TARGET.md)).

| Crate | Twin |
|---|---|
| `codegen/baseline` (`x64_backend`) | `aarch64/baseline` |
| `codegen/quick` (`flat`) | `aarch64/quick` |
| `runtime` | `aarch64/runtime` |
| `abi/tables` (`tables`) | `aarch64/tables` |
| `abi/ffi/adapters`, `abi/ffi/hosted` | `aarch64/adapters`, `aarch64/hosted` |
| `machine` (new, crate `machine_constants`: a machine's constants for `link`, `object` and `build`; `x86/machine` is already named `machine`) | `aarch64/machine` |
| `link` | `aarch64/link` |
| `abi/tables/listings` | `aarch64/tables/listings` |
| `x86/assembler` | `aarch64/virtual` |
| `codegen/optimizing/lowering` (for the wrapper of shared generic code) | `aarch64/o3/lowering` |
| `codegen/optimizing/x86/{asm,layout,assemble}`, `codegen/optimizing/emit` | `aarch64/o3/{asm,layout,assemble,emit}` |
| `codegen/plain`, `build` | `aarch64/plain`, `aarch64/build` |

`codegen/quick` has a twin, `aarch64/quick`, which a dev build uses. `codegen/optimizing` stays as it is down to selection, and the crates below it have twins in [`aarch64/o3`](o3/README.md), which an O3 build uses.

On AArch64 the hash of the source in the header of each file that the compiler writes is not the twins' hash. Bazel's covers x86-64's crates, not the twins that are compiled in their place. The bootstrap's covers the twins, but not the folders of `aarch64/link` that are links to the x86-64 linker's. So a check for stale files can miss a change in a twin, or in those folders.

## Registers

Every register keeps the role that its x86-64 counterpart has in `codegen/baseline/refinement/specs/Convention.antt`, as in the [stage-0 backend](../../../bootstrap/backend-aarch64/README.md):

| x86-64 | rax | rcx | rdx | rsi | rdi | r8 | r9 | r10 | r11 | rbx | rbp | r12 | r13 | r14 | r15 | rsp | xmm0-7 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AArch64 | x9 | x3 | x2 | x1 | x0 | x4 | x5 | x6 | x7 | x19 | x29 | x20 | x21 | x28 | x27 | sp | v0-v7 |

- Words go in `x0` to `x5` (rdi, rsi, rdx, rcx, r8, r9), and the rest on the stack. Results come back in `x9, x2, x3, x1, x0, x4, x5` (rax, rdx, rcx, rsi, rdi, r8, r9), up to 56 bytes. Floats go in `v0` to `v7`.
- Rattle's code never writes `v8` to `v15`, whose low halves AAPCS64 has callees keep, so code that C calls needn't save them.
- `x6` holds a generic function's tables (r10), `x7` the address for a result (r11), `x28` the distance to the thread locals (r14), and `x27` the stack's limit (r15), with 4112 bytes kept below it.
- A function keeps `x19`, `x20`, `x21`, `x27`, `x28` and `x29`, which AAPCS64 also has callees keep.
- `x16` and `x17` are scratch for a single step: an assembler helper may overwrite them, and so may anything between a call and its target. An indirect call or jump goes through `x16`.
- `x8` holds a system call's number inside the runtime. A system call's routine returns its result in `x9`, as a function returns a word, and leaves `x0` changed, since Linux puts the result there: unlike x86-64's `syscall`, it doesn't keep every argument register.
- A routine of the generic tables (`aarch64/tables`) may change `x0` to `x7`, `x9`, `x16`, `x17`, `x30` and the flags, and keeps nothing below `sp`: its caller lowers `sp` for its arguments and raises it after.
- `v16` to `v19` are scratch for vector and bit-count helpers.

## Frames and calls

- `sp` is always a multiple of 16, at entry too, where x86-64 has `rsp % 16 == 8`. The return address is in `x30`, not on the stack.
- A frame starts with `stp x29, x30, [sp, #-16]!` and `mov x29, sp`, so the old frame is at `[x29]`, the return address at `[x29 + 8]`, and the seventh word on at `[x29 + 16]`, as on x86-64 after `push rbp`. It ends with `mov sp, x29`, `ldp x29, x30, [sp], #16` and `ret`.
- A call to a symbol is `bl`, which the linker fills in (`Field::Branch26`). An address of a symbol is `adrp` and `add` (`Field::Page21`, `Field::Low12`), from `Assembler::refer(RelativeOp::LoadAddress(r), symbol)`.
- Code that isn't compiled, and a stack that overflows, stop with `brk #0` (SIGTRAP, exit 133). A panic is `udf #0` (SIGILL, exit 132).
- **Programs over 4 GiB:** an `adrp` reaches 4 GiB, so `link::link` refuses a larger executable (`TooLarge`). The linker's proof covers what `link` writes: images up to 4 GiB, with veneers where there is more than 128 MiB of code. Builds that claim no theorem go through `link::link_far`. When `link` says `TooLarge`, it sends each `b`, `bl` and `adrp` through a stub of 32 bytes that holds a 64-bit offset and stands after the function's own code. The link tests check where each stub leads in a file with statics past 4 GiB, and that `link_far` writes the same bytes as `link` when everything is in reach. The manual tests `//tests/config:large_code` (about 7.2 GB of code) and `:large_data` (6.6 GB of statics) haven't run.
- A function's code may be at most 128 MiB. The linker refuses a larger one by name. x86-64's limit is 2 GiB.
- Code of 128 MiB or more has veneers (`DIRECT_REACH` is one byte under 128 MiB): a `bl` reaches 4 bytes less ahead than back.
- Atomics are single LSE instructions (`ldaddal`, `swpal`, `casal`, `ldar`); ARMv8.1 is required. A MIR fence is `dmb ish` and then a locked add of 0 to a byte of the frame's own (`ldaddalb`): the barrier orders the thread's other accesses, and the add is the atomic update by which the proof's model performs a fence. It costs one atomic more than `dmb ish`.
- After `cmp`, AArch64's carry is set when there is no borrow, the opposite of x86-64. `Below` is `lo`, `AboveOrEqual` is `hs`. After `fcmp` a NaN is unordered: `eq`, `mi`, `ls`, `gt`, `ge` are false and `ne` true.
- `ldr` and `str` take a scaled 12-bit or a signed 9-bit offset. A larger offset goes through `x17`. `add` takes 12 bits, shifted by 12 or not.

## The baseline twin's two ways to emit

`aarch64/baseline` emits through `Codegen` in two ways, into one assembler, so they mix within a function:

- **x86-shaped**, from `virtual/src`: the x86-64 instructions that the baseline used, each lowered to AArch64. Most code ports this way with little change. The top of `virtual/src/lib.rt` says which flags each lowered instruction leaves and how each condition maps. What it can't lower faithfully it refuses as it compiles, and never emits wrong.
- **native**, `Codegen::emit_native` with its jumps, references and labels: AArch64 instructions as they are. It is the way for thunks and return addresses, flags that live across several instructions, atomics, 128-bit division, vectors and float compares.

Threads share the tables of generic functions. After the load of a table's ready word the baseline generator and its proof have a `dmb ish` (`UnlessReady`): the table's other words are read by addresses that don't depend on that word.

## Linux

System calls are named by their x86-64 numbers in the call table, which the language keeps as its interface. The AArch64 runtime gives each its AArch64 number (`bootstrap/backend-aarch64/src/Runtime/Numbers.antt`), and translates what differs: the legacy calls without an AArch64 number into their `*at` forms, open flags, and `struct stat` and `epoll_event` layouts. Pages are 4096 bytes.

## What the linker's proof owes

- A far target of a branch is a multiple of 4 (`HasVeneer.is_target`, `assembler/specs/Loaded.antt`): it is a function or a runtime routine, which layout aligns, or a C function, which the C ABI aligns.
- Each routine of the image starts at a multiple of 4 (`Host.entry_is_aligned`, `baseline/refinement/specs/Host.antt`), for indirect calls and jumps.

## The runtime object

What the compiler knows of the arm64 runtime object is x86-64's `IsRuntime`, field for field (`runtime/specs/Object.antt`). Its routines are AArch64 code; an overflow is `brk` and `udf` where x86-64 has `int3` and `ud2`, and a panic is `udf`. An entry of the table of system calls has a fourth part, the call's form, which says what the routine does beyond passing the call on (`runtime/specs/Calls.antt`).

## The linker's memory

Linking a large executable takes memory in proportion to its objects. Where code is over 128 MiB the linker holds a second copy of every object, with veneers. x86-64 makes the same second copy from 2 GiB on (read from the source, not measured).

## Page sizes

An executable runs on kernels with 4, 16 and 64 KiB pages; the theorem's Linux model has 4 KiB pages. `link/` starts the text and the variables on multiples of 65,536 and says so in `p_align`, and the launch probe rounds the stack limit down to the same. `link/tests/page_sizes.sh` runs programs under QEMU on one kernel of each size.

The padding is written zeros, which compress. Moving only the virtual addresses (file offsets as before, the text loaded 64 KiB higher and the variables 128 KiB, `p_offset` still congruent to `p_vaddr` modulo 64 KiB) would make the file smaller. It is not done: the lemmas of `specs/Mapping` would have to allow an offset that differs from the address, and the file page of the read-only data would also be mapped executable. It has not been built or run.

## Working on it

- `bazel build LABEL` compiles a crate and every crate below it, with the twins. It checks no proof: that is a `theorem_test` (`BAZEL.md`).
- [`bootstrap/backend-aarch64`](../../../bootstrap/backend-aarch64/README.md) is the stage-0 backend, a second and unproved AArch64 backend written in AnTT, which compiles the first compiler without x86-64: its `Runtime.antt` is a working AArch64 runtime, and `Statements/Calls.antt` a working calling convention, to port from.

## What is proved

In the table, a label stands for `bazel test --define=a64_logic=on //compiler/backend/aarch64/LABEL`. All are in the suite `:proved`. A part that isn't in the table is tested only.

| Part | State | Checked by |
|---|---|---|
| `assembler`, `virtual` (every x86-shaped instruction's lowering, the labels and the veneers) | proved | `assembler:a64_assembler_test`, `virtual:assembler_test`, `proofs/virtual_theory:virtual_theory_test` |
| `object`, `tables`, the table runtime, `adapters`, `hosted` | proved | `tables:tables_test`, `proofs/abi/tables/runtime:runtime_test`, `adapters:adapters_test`, `hosted:hosted_test` |
| the linker, and the linking of the generator's output | proved | `proofs/link:link_test`, `proofs/x64_linking:x64_linking_test` |
| the code generator: its contracts, and that it implements MIR | proved | `proofs/x64_backend:x64_backend_test`, `proofs/x64_refinement:x64_refinement_test` |
| the processor, under the generator | proved | `proofs/a64_processor:a64_processor_test`, `proofs/a64_chip:a64_chip_test` |
| the model of an AArch64 Linux process, and the last step to Linux | proved | `proofs/a64_linux_claim:linux_test` |
| `runtime` | proved | `runtime:runtime_test` |
| `runtime/theory`: the loading of a program (with or without veneers), the start code, the threads and the system calls | proved | `proofs/a64_runtime_theory:runtime_theory_test` |
| the joining theorem of the generator (`theory/final`) | proved from its hypotheses (`theory/final/README.md`) | `proofs/a64_final:a64_final_test` |
| the compiler's own statement: what `codegen`'s `executable_for` returns for linked objects (`IsLinked`) is built from the program (`IsBuiltFrom`), and those bytes meet each claim that is proved of the program. The claim is partial, as on x86-64: it speaks of what a run that ends did, so a run that hangs or overflows the stack meets it. Nothing checked says that the file the CLI writes came from `executable_for`: the CLI gets its bytes through `backend::build`, whose contracts are not checked on arm64 | proved of the contract, for programs whose system calls are plain (below); with O3 the backend also owes `IsOptimized`, which the CLI's does not meet | `proofs/codegen:codegen_test`, `proofs/cat:a64_cat_test` |
| what the compiler builds beside others: the program that it checks, and the one whose files it writes | proved, under the same premise | `proofs/beside:beside_test`, `proofs/assembled:assembled_test` |
| the O3 generator's instruction list (`o3/asm`), and parts of its rules | proved | `o3/asm:x64_asm_test`, `proofs/o3_rules:o3_rules_test` |
| the code that the dev (`quick`) and O3 generators write | not proved, tested only | |

## What is open

- **Tests of the theorem's claim.** `linux_tests` runs small arm64 files on the Linux model: one exits with 0, and the claim refuses a file that panics, an empty file and a wrong count. `codegen_theorem_tests` has `codegen/tests/theorem`: no file that exits with 0 or only panics is built from the program that returns 7, and ill-formed MIR doesn't meet the premise. It also has what x86-64's tests say of calls, lists, descriptors, settings and MIR's table (`Commands`, `Descriptors`, `Files`, `Lists`, `Requests`, `Settings`, `Updates`). `Pipe`, `Stack` and `Ending` run arm64 code: a broken pipe's signal, a stack that overruns its limit, and a process of two threads that ends. `Arrivals` and `Rights` too: a signal that waits to be read, and accesses to a page without the right. `Clauses` too: one case for each clause of the statement that the other runs don't depend on. `Streams` too: a program that copies what it reads, and one that skips a byte, which the claim refuses. `Limits` too: what a limit on `main` rules out of an executable, and which calls it lets a filter refuse. `TinyFile` is the smallest executable that starts as the runtime does, with its parse. `Kills`: a kill of the process excuses no death of its own making. `Terminations`: the signals that end a process excuse nothing once a program ignores, blocks or catches them. `Reports`: a report shows with MIR's bytes, and no `pwritev2` of the program's passes for one. `Hanging`: a claim to end has to name each call that it needs to return. `NewMemory`: a thread may not use memory that the kernel is still mapping for another. x86-64's `Races` has no twin: it shows on x86-64's model why `fetch_or` is a loop in MIR, and MIR is the same for both. `Vdso`: a host may describe a vDSO that exports the clock, and may not leave the clock out. `WrongFiles`: a file that skips its call and one that waits with `wfi`, which the model doesn't decode, are refused. x86-64's third, which spins forever, is not ported yet: a round of `b .` gives the registers back equal but not as the same terms, so it needs an equality of register tables first. `Forgers`: files that ask Linux for more than their one page, or in a way that is meant to fail, are refused. `Filters`: what hello needs of a `seccomp` filter, and that each call it doesn't need may be refused. arm64 has no counterparts yet of the other modules of `refinement/linux/tests`, whose files hold machine code or a vDSO.
- **The compiler that runs.** The CLI is built in the default view. Some of what it runs is proved in no view: `build`, `quick`, and O3's `emit` and `assemble`. For the rest, the text that was proved is the AArch64 view's. No theorem covers how `disk.rt` writes the file, with its create and rename.
- **What a verdict writes** comes from `backend::build`, not from `executable_for`, so nothing checked says that the file went through what `IsBuiltFrom` is proved of.
- **`cat`, one program, another way.** Proved: `cat`'s MIR meets its claim, and so does any executable for which `IsBuiltFrom` holds of `cat`'s 14 crates. `baseline_driver::steps::executable` returns only such bytes for the crates that it takes. The claim: what `cat` writes is a prefix of what it has read; status 0 means that the input ended and all of it was written; status 1 means that a read or write failed. It may also stop for lack of stack or memory, even at its start. `proofs/cat/verify.sh` writes that executable and runs no copy that differs from it. Trusted: the unproved run of the driver and that its output is the file that runs; that the limits, `main` and crates in its input, in order, are the theorem's (`proofs/cat/specs/Tie.antt` states this, and no test here checks it); that the default build compiles the text that was proved; the checker and its native arithmetic; the models of the processor (with ARMv8.1 atomics) and of Linux (4 KiB pages, 48-bit addresses, SIGPIPE not blocked, no filter on the calls it needs). Open: reading the input as separate pieces. [How to repeat it](proofs/cat/README.md).
- **The 40 translated system calls** are outside the theorem (below).
- **Several threads**: the model of memory is stronger than AArch64's (below).
- **Foreign code**: as on x86-64, a hosted image with C code isn't covered.
- **The dev and O3 generators' code** is not proved.
- **`build`'s own contracts** are not checked on arm64: `quick` and some of O3's crates, which are below it, are unproved, so a theorem of `aarch64/proofs/build` waits for them. The passes' guard and the optimizer's were checked in a trial crate of those modules alone.
- **Plain programs**: see below.
- **Programs over 4 GiB.** A program that takes more than 4 GiB of memory links through far stubs, and no theorem covers it. A function with more than 128 MiB of code is refused (above).

## Plain programs

The theorem is about a plain program: its MIR names none of the translated system calls (`IsPlain`). Of the source program that is a premise, and it is the only one meant to stay. The specializer's (below) is not discharged yet. A step that makes new MIR has to keep a plain program plain.

| step's theorem (`proofs/`) | premise | who discharges it |
|---|---|---|
| `inlined`, `folded`, `recurred` | `KeepsPlain` of the pass | the build twin's guard: `passes.rt` per pass, `optimize.rt` once on the optimizer's result |
| `pruned` (with `Hollowed`, `Vacated`) | `KeepsPlain` | the same guard |
| `one_thread` | `KeepsPlain` three times: pruning, making atomics plain, optimizing | the same guard |
| `rewrite_theory`: `rewritten_build`, the `Passes` record | `KeepsPlain` of the new sources and of the rewrites | the same guard; `steps.rt`'s `executable_from` refuses with an error |
| `specialized`: `items_are_built_fast` | `ArePlainVersions` | **nothing yet**: `plain`'s `add_function` walks one version, and `build`'s `steps.rt` calls it only to name the function that a refused rewrite made unplain. The walk can't serve a version that was compiled directly: the premise asks that there is none |

On AArch64, the theorem of an executable with specialized versions assumes that each version was written as MIR and makes only system calls the theorem covers (`ArePlainVersions`). The build does not check this yet, and no build with a directly compiled version (dev builds) can meet it. To close it: the build walks each written version, and the specializer's contract states the same of each directly compiled one.

The guard is checked only in a trial crate of its two modules, since `build`'s contracts are unproved on arm64 (above). `executable_from`'s guard has no proof at all; only tests run it.

## What the theorem assumes of the processor

**The processor** is ARMv8.1 with LSE atomics. Nothing checks this at startup, as nothing checks for x86-64-v3 on x86-64. On an older processor a program may die by `SIGILL`.

**The order of memory.** The model of the machine is x86-64's with this processor's instructions put in: a thread's stores reach memory in their order, and only a load may pass an earlier store of its own thread (total store order). AArch64 allows more: two loads, two stores, or a load and a later store may change places.

- **One thread** needs no assumption: a thread sees its own accesses in program order. "One thread" means that the program spawns none and shares no memory with anything that runs beside it: no shared mapping with another process, and none that the kernel writes behind the program, as with `io_uring`.
- **Several threads** are covered only for a processor that reorders no more than the model does, which is not true of AArch64 in general. **That includes threads that share only through locks.** They are expected to run right, since a verified program has no data race and locks are built on `casal`, `swpal` and `stlr`, but that is an argument about the machine code, the runtime's included, and no proof here makes it. The theorem doesn't check that an ordered access is an ordered instruction: the model treats `ldar` and `stlr` as `ldr` and `str`, and only tests check the choice. It also takes Linux to order memory where a thread starts, wakes another or ends.

The generator emits `ldr` and `str` for plain accesses. Atomics and fences are emitted for the real, weaker order (`ldar`, `stlr`, the acquire and release forms of LSE, `dmb ish`), and the start code has a `dmb ish` before `main`, but no proof here speaks of that order.

**The litmus tests** (`model/tests/litmus`) run the lowerings of atomics and fences on the processor. All passed (the command is in [`model/tests`](model/tests/README.md)), with the three tests of atomicity, on an Apple processor in a Linux virtual machine. That is weak evidence for message passing, load buffering and independent reads: their controls, which have a barrier missing, never showed the reordering either, so the test could not have seen it. Only store buffering's controls did. They say nothing of plain accesses in a compiled program.

## System calls outside the theorem

The arm64 theorem covers the 261 calls of 301 that the routine passes to Linux with only the number and the width of the arguments changed (forms 0 and 1 of `runtime/specs/Calls.antt`). To count them: `python3 -c 'import re; r = re.findall(r"\(\"\w+\", \d+, \d+, (\d+)\)", open("runtime/specs/Calls.antt").read()); print(len(r), sum(f in ("0", "1") for f in r))'` in this folder prints `301 261`. These 40 are built and tested, but not covered: `open`, `openat`, `openat2`, `dup2`, `stat`, `lstat`, `fstat`, `newfstatat`, `access`, `readlink`, `getdents`, `rename`, `unlink`, `mkdir`, `rmdir`, `link`, `symlink`, `mknod`, `chmod`, `chown`, `lchown`, `utime`, `utimes`, `futimesat`, `pipe`, `pipe2`, `eventfd`, `epoll_create`, `inotify_init`, `epoll_wait`, `epoll_ctl_add`, `epoll_ctl_mod`, `time`, `getpgrp`, `semctl_stat`, `fcntl_getfl`, `poll`, `select`, `epoll_pwait`, `epoll_pwait2`. A program that may make one of them is outside the theorem.

The trace and the theorem name a call as the language does, by its row in the language's table, whose numbers are x86-64's. Linux on AArch64 numbers its calls differently, so the arm64 statement reads the row back from the AArch64 number with the inverse of `numbers` in `runtime/specs/Calls.antt`.

The compiler's statement (`IsBuiltFrom`) is only about a program that makes none of these 40 calls. A program that makes one is still compiled and runs.

The reason is the trace. It names the call that the program made, and Linux gets another one. The routine marks its `svc` with the program's call number, which Linux ignores, but no theorem reads the mark yet.
