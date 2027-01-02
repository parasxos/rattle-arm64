# LLVM from the compiler's MIR, an experiment

Nothing here is proved, and nothing here is part of the compiler. `println!` and `std`'s own code
aren't translated: a C `main` prints the result. The table behind a `dyn` call is the translator's
own array, indexed by the method number that MIR names, not the table that the compiler builds.

[translate.py](translate.py) lowers the MIR that one function of [example.rt](example.rt) reaches
into LLVM IR: a generic function at two types, a padded struct, an `Option` in a niche and one
`dyn` call. The MIR is the compiler's saved file from its `mir` step, printed by
[mir-text](../../arm64-evidence/validate/dump/main.rt) with `--layouts`. Sizes, alignments, tags
and field offsets are what the compiler's own `backend/abi/layout` crate computes there.

One command compares it with native Rattle at both levels. It needs a Rattle installation for this
Mac and a folder that doesn't exist yet:

```sh
python3 -B macos/llvm-mir/check.py "$KIT" /tmp/llvm-mir
```

It refuses a generic left unresolved, a statement that the translator doesn't have and a field
moved outside its type, and it sees another answer after a field offset is moved.

## Limits

One program. Calls go to functions whose MIR is at hand, with no generic argument taken from a
table. Arithmetic is wrapping addition, subtraction and multiplication. Whatever else the MIR
holds is refused by name. A finite set of equal answers is not an equivalence.

## The compiler's support crates

[support.py](support.py) builds the crates under `compiler/mir` through LLVM, `std` and the
libraries below it included. The installed compiler writes each crate's MIR, [dump](dump/main.rt)
prints every declaration and function of it, and [emit.py](emit.py) lowers them in dependency order,
one module for each crate. A generic function is copied for each set of arguments, and a `dyn` value
points to a table of the translator's own. Every layout is what the compiler's `backend/abi/layout`
crate computes, asked of `dump` as a server. [runtime.c](runtime.c) answers the system calls with
the Mac port's [shim](../../rattle/compiler/backend/aarch64/macos/shim.c).

```sh
python3 -B macos/llvm-mir/support.py "$KIT" /tmp/llvm-support
```

It links [smoke.rt](smoke.rt), which uses ids, names, the file encoding and MIR's statement buffer,
and wants what native Rattle prints for the same file from the same sources. It took under seven
minutes on an M2 Max under load. Two controls: a changed constant in `base` changes the output, and
a statement that the translator doesn't have is refused by name, at build and again when the
function is called.

`missing.tsv` in the folder is the inventory. On this checkout it has the calls that arm64 has only
in another shape and that `runtime.c` doesn't make yet (`poll`, `select`, `epoll`, `time` and
others, all in `std::os::linux`), and one generic method in a `dyn` table. Not met in these crates,
and refused if met: SHA-256 lanes, saturating shifts, coroutines, a witness that only runtime knows
as a generic argument, and foreign calls.

Limits: nothing here is proved. The smoke test runs a small part of what is built, so most of the
translated functions have only been compiled. Values are passed by pointer, not in Rattle's ABI, so
these modules can't be linked with the compiler's objects. Threads and most system calls are
written and not tested.

## The whole compiler through that host

[hosts.py](hosts.py) builds the compiler's command with the steps that compile, `compiler/cli/bootstrap`,
three times from one set of sources: through LLVM as above (clang -O1), and with the installed kit
at baseline and at -O3. AnTT prints the table's listings that all need. The scripts below take the
folder that it makes.

```sh
python3 -B macos/llvm-mir/hosts.py "$KIT" "$ANTT" /tmp/hosts
```

[frontend.py](frontend.py) runs the frontend of each on the standard library and on the two crates in
[names](names), with re-exports, globs, renamed imports, a trait and a macro. Interfaces, codegen
interfaces and MIR have to be the same byte for byte. Controls: a name that resolves elsewhere
changes the program's MIR, and all refuse a missing name in the same words. This comparison found a
fault of the translator (a widening multiply that lost what it adds), which is fixed, and
`support.py`'s smoke test now has a line for it.

```sh
python3 -B macos/llvm-mir/frontend.py /tmp/hosts /tmp/frontend
```

[complete.py](complete.py) has the LLVM-built compiler compile every crate of the whole command,
`compiler/cli/rattle`, with optimizer and prover, as baseline objects, and links it as
[macos/hosted](../hosted/README.md) does. AnTT isn't built here: `$BRIDGE` is a `librattle_host.a`
with it that fits the generated shims, and `$BUNDLE` has the three generated crates of
[macos/rebuild](../rebuild/REGENERATE.md). [full.py](full.py) says which compiler runs each step. The
command that comes out builds the project in `names` in its three modes, baseline, Quick and -O3,
then [proved.py](proved.py) has it prove and build a program, which exits with 42, and refuse the
same program with a false contract. `manifest.json` has the SHA-256 of every file. The proofs of the
standard library take about an hour the first time; `--cache` keeps them.

```sh
python3 -B macos/llvm-mir/complete.py /tmp/hosts /tmp/complete \
  --bundle "$BUNDLE" --bridge "$BRIDGE" --kit "$KIT" --cache /tmp/proofs
```

With `--target compiler/cli/bootstrap` it makes the bootstrap compiler instead, without optimizer
and prover, and needs neither file.

[rebuild.py](rebuild.py) has the native-built compiler compile the same target, and compares every
file, the executable among them, with those of `complete.py`. Control: a changed constant changes its
crate's files. What the two builds trust together is listed at the top of the script.

```sh
python3 -B macos/llvm-mir/rebuild.py /tmp/hosts /tmp/complete /tmp/rebuild --bundle "$BUNDLE"
```

[timing.py](timing.py) times the three compilers on three programs in [workloads](workloads), and with
`--graph` on the compiler's own crates (the whole command's with `--bundle`), and checks that they
write the same files. `times.json` says how each compiler was built and has every time of one run:
Apple M2 Max, macOS 27.3, load 2.2 to 5.3, three rounds. Seconds, median (lowest to
highest). A workload is compiled and linked on one thread. The compiler is every compile step of
every crate, without the link, two crates at once.

| work | LLVM host | kit, baseline | kit, -O3 |
|---|---|---|---|
| arithmetic | 0.73 (0.68 to 0.76) | 2.02 (1.97 to 2.07) | 0.51 (0.50 to 0.54) |
| map | 0.72 (0.69 to 0.76) | 2.02 (2.02 to 2.11) | 0.49 (0.49 to 0.50) |
| matrix | 0.74 (0.70 to 0.77) | 2.06 (2.02 to 2.08) | 0.54 (0.50 to 0.55) |
| the compiler, 223 crates | 73.2 (72.1 to 74.7) | 427.4 (418.5 to 427.6) | 15.7 (15.3 to 16.1) |

Every range is under 12% of its median, far below the gaps between the hosts. This is one machine and
one run. The LLVM host is built with clang -O1 only, from MIR that kit 0.4.2 wrote, so it says
nothing about what LLVM could reach.

```sh
python3 -B macos/llvm-mir/timing.py /tmp/hosts /tmp/times --graph --bundle "$BUNDLE"
```

Limits: nothing here is proved about these compilers. The proved program is proved by the command's
own checker, which is the Rust code of the bridge and was not built here, and no theorem covers the
command, its baseline objects or the link. The MIR that the LLVM-built compiler comes from was
written by the installed kit. The link of the whole command uses Apple's tools.
Equal files show that builds behaved alike on these inputs, not that they are right.
