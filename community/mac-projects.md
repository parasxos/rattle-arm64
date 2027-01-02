# Check a Rattle project on an Apple Silicon Mac

These commands use [Rattle ARM64 0.4.3](https://github.com/parasxos/rattle-arm64/releases/tag/v0.4.3).
Start in a trusted, disposable copy of each linked project. Use a fresh
terminal with `set -e` to stop if a step fails. Each recipe was tried on an
M2 Max with macOS 27.3. These are local compatibility results. No upstream
integration or maintainer endorsement is implied.

## Keep the Todo entry point as main.rs

[Todo](https://github.com/zhtkrky/rattle-todo/tree/db84a86afc215d190a59d1ca5ea2060271c8bc78)
mixes Rust dialect I/O in `main.rs` with a checked rule in `rules.rt`.
Renaming the entry point to `.rt` changes the dialect and produces a
`Vec<Task>` drop error. Keep both names.

```sh
out=$(mktemp -d)
printf 'todo src/main.rs std\n' > todo.crates
rattle-mac todo.crates -o "$out/todo"
printf 'add Feed cat\ndone 1\ndone 1\nlist\nquit\n' | "$out/todo"
```

The program MIR check passed. The executable printed `Completed task 1.`
followed by `Task 1 is already complete.` and listed one completed task.
The [rule in isolation](https://github.com/zhtkrky/rattle-todo/issues/1)
also caught an intentional change to its return value.

## Run the test in the rtly starter

From the [binary starter](https://github.com/rattlery/rtly/blob/b35bfebb3c0bf4b86408cf84c7b44dadb8a0a55e/cmd/rtly/newcmd.go#L73-L115),
name the source file explicitly. Without an argument the test command
looks for a Maraca manifest.

```sh
out=$(mktemp -d)
rattle-mac test src/main.rt
rattle-mac src/main.rt --prove -o "$out/hello"
"$out/hello" Ada
```

The test checked that the low half of 65537 is 1. Changing the expected
value to 2 in a scratch copy made it fail. The test runner skips proofs.
The separate build checked the MIR contract. The program printed 4464 as
the low half of 70000. We used the starter templates directly. This did
not exercise rtly's resolver, publishing or Bazel.

## Check the RattleView Counter without Docker

From [RattleView](https://github.com/lhassa8/rattleview/tree/5ed8d9184f98d8f9232a8e38cce42782c380cc82),
stage the kit, the example and the upstream proof harness together.

```sh
out=$(mktemp -d)
mkdir -p "$out/rattleview" "$out/myapp" "$out/uses/src" "$out/uses/proofs"
cp -R crates/rattleview/src crates/rattleview/proofs "$out/rattleview/"
cp -R examples/counter/src examples/counter/proofs "$out/myapp/"
cp scripts/prove/main.rt "$out/uses/src/main.rt"
cp scripts/prove/main.antt "$out/uses/proofs/Lib.antt"
cat > "$out/app.crates" <<'CRATES'
rattleview rattleview/src/lib.rt std
myapp myapp/src/lib.rt std rattleview
uses uses/src/main.rt std rattleview myapp
CRATES
rattle-mac project "$out/app.crates" -o "$out/check" --explain "$out/report.json"
```

The 19 staged files matched the upstream source. The program MIR check
passed and linked. This uses the Mac driver directly. We did not run
`rk prove`, the GUI or the executable.

## Include std for Sidefang's proofline

From the root of [Sidefang](https://github.com/Maokami/sidefang/tree/24baddb00fa8427e941989c06ffe3cfabcabc1ab),
declare the same standard library dependency as the engine's Bazel target.

```sh
cd engine
out=$(mktemp -d)
printf 'proofline src/main.rt std\n' > with-std.crates
rattle-mac project with-std.crates --prove -o "$out/engine" --explain "$out/report.json"
```

The checked build included the source, specification, proof and invariants.
It linked successfully. We did not execute the program. The Linux verifier
and replay still require their own toolchain and records.

All program verdicts here concern MIR. The driver reuses installed library
proof records and reports exclusions in the build output. No Mac process
theorem covers the executables.
