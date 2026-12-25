# The build's target

A build is for one target, `x86_64-linux` or `aarch64-linux`. With no `--target` it is for the machine that the compiler writes code for, so an x86-64 compiler builds for `x86_64-linux` as it always did, and an AArch64 compiler for `aarch64-linux`.

## `--target NAME`

Every step that reads source takes it, and every step of one build has to be given the same one.

- **The default** is the machine's own target, `machine_constants::TARGET` (`cli::arguments::machine_target`). The AArch64 build replaces that crate with its twin, as it does the backend.
- **A step that makes machine code takes only that target.** These are `object`, `imports`, `link`, `build`, and a `verdict` with no `--mir`. Asked for the other one, they stop with `this compiler writes code for ... only, and --target says ...`. The steps that check source or write MIR (`interface`, `codegen-interface`, `contracts`, `theorem`, `typing`, `verdict --mir`, `interpret` and the rest) take either, so an x86-64 compiler can check a program for AArch64 and write its MIR.
- **A verdict for `aarch64-linux`** on an AArch64 compiler writes the executable and notes that the theorem covers the program's MIR, and that no theorem covers the executable. The proved theorem (`IsBuiltFrom`, `proofs/codegen:codegen_test`) is about what `codegen`'s `executable_for` returns from the baseline generator. A verdict writes its executable with `backend::build`, whose contracts are not proved on arm64 ([PORT.md](PORT.md#what-is-open)). On an x86-64 compiler it needs `--mir`.

## An `asm fn` on AArch64

An `asm fn`'s machine code is x86-64's, so it is never linked into an AArch64 executable.

- **An unproved build runs the reference.** The machine code isn't in the crate's MIR. It is made only by the `theorem` step (`theorem/assembly.rt`, kept in `Theorem.assembly`) and linked only by a verdict (`cli/rattle/src/proved.rt`, `executable`, as `Program.assembly`). `object`, `link` and `build` read MIR, where an `asm fn` is its body, and `build/whole.rt` and `cli/verified/src/back.rt` pass `assembly: &[]`. The interpreter runs the body too.
- **A verdict has a stub in the function's place.** The stub calls the machine code, which has an id of its own and no MIR (`prover/src/link/stubs.rt`, `code_id`). `Verdict::references` has the function's body under that id. A function whose code needs AVX-512 and isn't allowed keeps its body, with no stub (`kept`).
- **On an AArch64 compiler** `executable` takes a verdict that has machine code (`verdict.assembly()` isn't empty) to `executable_running_references`. It builds `Verdict::crates_with_references`, which puts each reference in its stub's place (the stub has the reference's header, so nothing else changes), and passes no machine code. The verdict notes each such function: "`f` is an `asm fn`, and its machine code is x86-64's, so its body runs here". Without an `asm fn`, nothing differs.
- A reference is proved to meet its function's contract, and the callers see only that. But no theorem covers the program with the references in place, and none covers the AArch64 executable, which the other note says.
- **A program with foreign code** that names an `asm fn` has no verdict, on either machine (`NoAxiom`, in `prover/src/verdict/assuming.rt`).
- `verdict --mir` still refuses a program with machine code, for any target: a file of MIR holds no machine code, and a stub would call nothing.

- `Arguments.target` holds it. `cli/src/steps.rt` and the build step's `new_session` (`cli/rattle/src/build/jobs.rt`) give it to the `Session` with `set_target`, before the first `load`.
- The `Session` keeps it in `Configuration.processor`, so `cfg` and the layout check read one value. `lay_out` refuses a crate whose `#![targets]` lacks the session's target (`UnsupportedTarget`).
- A crate lists its targets in `#![targets(...)]`. Each crate it depends on has to support the target of the build (`DependencyLacksTarget`).
- `inputs.rt` adds `--target` to a crate's options checksum only when the target isn't the machine's, so what builds recorded before `--target` stays current.
- `--processor x86-64-v4+...` needs `--target x86_64-linux`, so it can't make an executable on an AArch64 compiler.
- Which backend writes the code is not read from the target. The host's overlay picked it (`overlay`, `PORT.md`), and the check above makes the two agree.

## What `cfg` answers

In `.rs` files, `expansion::Configuration.processor` decides `target_arch` (`x86_64` or `aarch64`). The rest is the same for both: `target_os = "linux"`, `target_endian = "little"`, `target_pointer_width = "64"`, `target_family = "unix"`, and atomics of 8, 16, 32 and 64 bits and `ptr`. `.rt` files may still use only `cfg(test)`, so a contract never differs by target.

## How the prover picks the instance

`logic/semantics/language` has `Target.aarch64`, the same record as `Target.x86_64`: LP64, little endian, 4 KiB pages, 8-byte atomics, no `has_fetch`. Because both are `abbrev`s, the two convert, and an aarch64 verdict rests on that.

The prover cites the instance through `target::instance(target)`, whose spec is `target_instance` in `prover/specs/Verdict.antt`. `for_target` wraps a term in `let_instance`, and `all_for_target` does so for a module. `check_typing`, `check_program` and `check_assuming` take the target and pass it down in `Host`. The final theorem, the typing of each crate and the start checks of statics use it.

Two things stay x86-64. The routines of an `asm fn` use `for_the_build`, which is `for_target X64Linux`. And `linux_host` (`logic/linux/host`) still has `target = x86_64`. If the two records ever differ, `linux_host` has to take the target.

A theorem's stored typing (`typed_with`) isn't marked with its target, so a typing step and its verdict must be run for the same one.

## `add-target.sh [--dry-run]`

It changes each line `#![targets("x86_64-linux")]` of the tree to list `"aarch64-linux"` as well. A line with no target and one inside a string are left alone, and running it again changes nothing. `--dry-run` only names the files.

A crate with no `#![targets]` line, such as each of the library's and each that the bootstrap generates, supports the target that it is built for and no other (`Edition::default_targets`). A dependency is asked only for the target of the build, so a crate that lists both may depend on one with no line. What it says of the other target is checked when it is built for that one.

## Limits

- `verdict --mir` of a program with an `asm fn` is refused for `aarch64-linux` too.
- `cli/verified` builds its `Session` for x86-64.
- `tests/language/errors/target.stderr` names `x86_64-linux`, the default of an x86-64 compiler, so an AArch64 compiler says `aarch64-linux` there.

## `aarch64-macos`

`--target aarch64-macos` is not a third target of the language. The crates are built for `aarch64-linux`, `cfg`
answers as there, and `build` and `link` then write the assembly that a Mac makes an executable of. No theorem
covers it. See [macos/README.md](macos/README.md).
