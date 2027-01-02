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

## The compiler's frontend in that host

[hosts.py](hosts.py) builds the compiler's command with the steps that compile, `compiler/cli/bootstrap`,
twice from one set of sources: once through LLVM as above, and once with the installed kit. AnTT
prints the table's listings that both need. The script below takes the folder that it makes.

```sh
python3 -B macos/llvm-mir/hosts.py "$KIT" "$ANTT" /tmp/hosts
```

[frontend.py](frontend.py) runs the frontend of both on the standard library and on the two crates in
[names](names), with re-exports, globs, renamed imports, a trait and a macro. Interfaces, codegen
interfaces and MIR have to be the same byte for byte. Controls: a name that resolves elsewhere
changes the program's MIR, and both refuse a missing name in the same words. This comparison found a
fault of the translator (a widening multiply that lost what it adds), which is fixed, and
`support.py`'s smoke test now has a line for it.

```sh
python3 -B macos/llvm-mir/frontend.py /tmp/hosts /tmp/frontend
```

Limits: nothing here is proved, the compiler built here has no optimizer and no prover, and equal
files show that the two builds behaved alike on these inputs, not that either is right.
