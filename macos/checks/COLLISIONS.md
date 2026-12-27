# Exports with the names of runtime imports

The [Mac runtime](../../rattle/compiler/backend/aarch64/macos/README.md) calls
about 120 functions of libSystem by name. If the program's image defines a
symbol with one of these names, the linker gives it the runtime's calls. Apple's
ld-27200 and LLD 21.1.8 both do so without a warning. With an own `_calloc` that
returns 0, a program ended with 125 before it began.

Both links now refuse such an image before they call the linker, and leave no
program. They read the names from the runtime's object files, so the list can't
get out of date. These checks need Apple Silicon, the Xcode command line tools
and LLD, and the second one also a hosted compiler with its library sources.

```sh
python3 -B macos/test_collisions.py -v
python3 -B macos/checks/collisions.py "$KIT/bin/rattle-host" --library "$KIT/share/rattle/library"
```

## Handwritten images

[test_collisions.py](../test_collisions.py) runs every case with both linkers.

| The image defines | Result |
| --- | --- |
| Every name that the linked runtime imports | Refused, and the message lists each one |
| `_getpid` or `_write` as a global, hidden, weak, common or absolute symbol | Refused |
| `_main`, `_rat_gate` or `_rat_linux_call` | Refused by the linker as a duplicate |
| `_getpid` and `_write` without exporting them | Runs, and the runtime keeps libSystem's |
| Other names, such as `_getpid2` and libSystem's `_getpgid` | Runs, and its export gives the right answer |

Without the check, the same `_getpid` links and the program gets its answer
instead of its process number.

## Rattle programs

Nothing has to be refused here. The [Mac writer](../../rattle/compiler/cli/src/macos.rt)
puts the whole program into the image and names only `_rat_image` and
`_rat_entry`, so an export of Rattle code can't meet the runtime's names.

[collisions.py](collisions.py) checks that. It adds an `extern "C"` export for
each imported name to [collisions.rs](collisions.rs), builds that with Baseline,
Quick and O3, links each with both linkers, and builds it with `rattle-native`.
The program calls all its exports, while the runtime writes, reads and removes a
file, starts a thread and prints. Its imports have to be those of a program
without exports.

All seven programs ran right on 2026-12-27 on an M2 Max with macOS 27.3 and the
published hosted compiler, each with 125 such exports.

## Libraries for C and Rust

[The direct LLVM library](../ffi/llvm/README.md) accepts only Rattle exports that
start with `rat_`, and only the declared functions from the C file. The Rust file
could export any name. One called `write` or `getpid` got the calls of Rust's
std, again without a warning from the linker. The build now refuses a name that
std takes from the system. The [tests](../ffi/llvm/test_llvm_ffi.py) try every
import of the library as a Rattle export, and call an unrelated export of a
library whose Rust file has a C name of its own.

## Limits

* The full compiler can't yet link a Rattle library or C code into a Mac
  program. Exports that foreign code calls are only covered in the LLVM subset.
* [The hosted compiler's own link](../hosted/README.md) has a third copy of the
  link command, without this check. It takes no program from a user.
* A name that only libSystem uses inside itself is not refused. Its calls don't
  go through the program's symbols.
