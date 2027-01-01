# Declared C functions

A Mac program can call C functions that it declares in an `extern "C"` block. Each takes up to eight
integers or Booleans and gives one or none back. The compiler writes the usual
[adapter](../../rattle/compiler/backend/aarch64/adapters/README.md) for each call and binds it to the
C name, and prints the list of names that it assumed. The C function runs on the thread's pthread stack,
where the runtime's own C does, not on the program's. Refused: any other signature, a variadic or generic
function, an `extern "C" fn` pointer to one, a name of `main` or `rat_*`, an object that defines a name of the
runtime, two declarations of one C name whose adapters differ, a second thread, and `-O3`.

[declarations.rt](declarations.rt) is the list that the checks here use, [callee.c](callee.c) its C
side and [main.rt](main.rt) the program. `getpgid` is libSystem's.

```sh
python3 -B macos/declared/check.py --kit PREFIX [--base PREFIX]
```

`PREFIX` is a Mac compiler built from this checkout with the kit's linker, `bin/rattle-native`. The check
runs once with that linker and once on the same prefix without it, and says which linked each program.
It builds the program, runs it in a process
group of its own and compares what it prints, then tries what is refused. With `--base`, a compiler from
before this feature, it also requires `hello` to be the same file from both.
[`macos/bootstrap/build.py`](../bootstrap/build.py) builds such a program with Apple's tools, as the
kit's linker takes no C functions. With the C object in `RATTLE_OBJECTS` it links functions that are
not libSystem's.

## Checked calls with Mac kit 0.4.2

On Apple Silicon with Xcode command line tools, Python 3.11 or later and the installed 0.4.2
proof records, run

```sh
KIT="$(brew --prefix rattle-arm64)/libexec"
python3 -B macos/declared/released.py "$KIT"
```

[released.py](released.py) checks the installed manifests against 0.4.2, source
`5682cfff3f6e0c4182c35f7bc048be98712c1c17`. It pins the logic and seven library proof records,
ignores the user cache and stops on a missing or mismatched record. It uses the kit's hosted
driver and `rattle-host` for a fresh application theorem and
`verdict --target aarch64-macos --baseline --axiom app`. The kit's runtime and Apple tools link
the assembly from that verdict. There is no bootstrap compilation of the program.

On macOS 27.3 the [original](assuming/src/main.rt) and a [separate pair of integers](scope/pair.rt)
got conditional MIR verdicts. The checker prints each complete `.axioms` record. Every safe C
function below is assumed safe on its declared inputs, with valid results and no exit. The
additional clauses apply on return. The last column reports observations from running the program.

| Assumed C function | Additional clause | Observed |
| --- | --- | --- |
| `getpgid(i32) -> i32` | None | Process group equals the child's PID |
| `declared_widths(u8, i16, u32, u64) -> u64` | None | `1004000000197` |
| `declared_both(bool, bool) -> bool` | Conjunction | `true false false false` |
| `declared_eight` with eight `u64` arguments and a `u64` result | None | `12345678` |
| `declared_pair(usize, usize) -> usize` | Address minus length, floored at zero | `true true false` |

For each resolved signature the checker derives a C prototype for Clang and the loads and
extensions in [Calls.antt](../../rattle/compiler/backend/aarch64/adapters/specs/Calls.antt).
The first six words come from saved registers at `x29 - 160` through `x29 - 120`. The next two
come from `x29 + 16` and `x29 + 24`. C takes them in order in `x0` through `x7`. The adapter
extends narrow integers by signedness, takes the low bit of each Boolean and moves the C result
from `x0` to `x9` with the same extension rule. The [word check](#the-adapters-words) matched
26, 31, 31, 32 and 26 instructions respectively. Loading the length into the address register
instead was detected at word 19, counting from zero.

### Direct byte slices are refused

Run only [the minimal example](scope/bytes.rt) with
`python3 -B macos/declared/released.py "$KIT" --case bytes`. The verdict step rejected
`declared_bytes(x: &[u8]) -> usize` before writing assembly or an axiom record.

```text
error: unsupported C signature of `declared_bytes`: a macOS program declares up to eight integers or Booleans, and one or none back
```

The separate `--case pair` test passes `xs.as_ptr() as usize` and `xs.len()` explicitly.
[Its C function](scope/pair.c) only subtracts integers. It never dereferences the address.
The test uses an empty slice, three bytes including an embedded zero, and an intentionally
wrong expected length. This checks transport of the two words. It gives no evidence about
reading the bytes from C, their lifetime, or ownership. All C contracts remain assumptions.
The verdict covers the program's MIR under those assumptions. The word comparison and the
executions are tests. No theorem covers this Mac executable.

### A checked Rattle slice wrapper

Run `python3 -B macos/declared/released.py "$KIT" --case bridge` with the same kit.
[The wrapper](scope/bridge/src/main.rt) takes one safe `&[u8]`. It calls
`declared_pair(xs.as_ptr().addr(), xs.len())`, then returns the pointer, count
and reply. Its checked postconditions give the input length and the reply
as the returned pointer's address minus the input length, floored at zero.
These clauses alone would allow a pointer from another slice.

[Two AnTT proofs](scope/bridge/proofs/Lib.antt) inspect the application's
generated MIR in the same theorem step.

* `shape` checks the parameter is `RefSlice<u8>` and equates the whole body
  to six statements. The function IDs come from the compiler's contracts.
  Both accessors read local 0. The address operation consumes local 2, the
  pointer. The declared call reads locals 5 and 3, in that order.
* `arguments` projects the actual body on an arbitrary slice value with
  pointer `p` and count `length xs`. At the declared call the result is
  exactly `(p.address, length xs)`. The projection models the core accessors
  by the same `field_at` operations as their `Reads` rows, fields 0 and 1,
  and `addr` by its address clause. It stops before the foreign body.
  This is a calculation over this MIR and these accessors. It does not
  prove a general MIR interpreter.

The control substitutes `b"wrong".as_ptr()` while keeping the original
slice's length. Both proofs must fail before a verdict is issued. The
positive build takes just the [integer function](scope/pair.c) as a C axiom.
The 26 adapter words and the observed `true true false` are separate tests.

The [signature check](../../rattle/compiler/cli/src/steps.rt) rejects
`crossing.is_slice(count)` in `is_declared_shape`. The bridge changes only
the Rattle caller. Direct C slice parameters remain unsupported.
An integer address grants no permission to read memory. There is no proof
of a C dereference, pointer lifetime in C, or the linked executable.

### Passing the bytes by value

```sh
python3 -B macos/declared/released.py "$KIT" --case slices
```

[declared_bytes](scope/slices/src/main.rt) admits a safe `&[u8]` of any
length at the Rattle boundary. The adapter copies each pair in order to
`declared_chunk(n: u8, a: u8, b: u8) -> u64`, then sends the final single
byte or an empty chunk. The last call therefore has count 1 or 0. Unused
positions are zero. No address crosses this boundary. The [C side](scope/slices/chunk.c)
makes its own two-byte array and passes a pointer and count to `encode`.
Only the leading `n` bytes belong to the slice. Applications that need
pointer identity, shared storage or a single C call on a long slice
cannot use this representation.

The sole foreign assumption in this verdict is that `declared_chunk`
is safe when `n ≤ 2` and returns a valid word with the
[specified value](scope/slices/specs/Lib.antt) on return. Bits 16 and up
hold the count. Bits 8 through 15 hold the first byte if present, and
the low eight bits hold the second if present. Absent bytes contribute
zero. We assume C respects the declared effects, does not exit and
retains no borrowed data. There is no termination guarantee.

The conditional MIR verdict checks the count and the entire result
sequence against the input. The [loop invariant](scope/slices/proofs/Invariants.antt)
equates the accumulated words followed by the remaining encoding to the
encoding of the original slice. [round_trip](scope/slices/proofs/Lib.antt)
proves by induction that decoding these words recovers every input byte.
Swapping two arguments in the full chunk fails the invariant before the
verdict. The C prototype and all 30 adapter words are checked separately.
The count, first and second bytes go through X0, X1 and X2, zero extended
from eight bits, and X0 returns to X9.

| Input bytes in hex | Observed words |
| --- | --- |
| Empty | `[0]` |
| `00 ff` | `[131327, 0]` |
| `41 00 ff 80 5a` | `[147712, 196480, 88576]` |

Direct `extern "C"` slice declarations still fail on 0.4.2. The checked
adapter is specific to this operation. The C implementation and linked
machine code of `declared_chunk` are outside the slice proof.

### A linked Boolean call

```sh
python3 -B macos/declared/released.py "$KIT" --case linked
```

This separate check repeats the original four-function conditional
verdict. [boundary.py](boundary.py) requires its exact declaration of
`declared_both(bool, bool) -> bool` with result `left && right`. The two
Booleans are canonical 0 or 1. Clang checks [the provider](callee.c)
against the prototype from that verdict. In the signed Mach-O file the
checker reads the symbol addresses with `nm` independently of the direct
branches, finds the adapter by its 31 words, and requires one incoming
`BL`. The final `BL` must resolve directly to `_declared_both` in this
file. This example uses no dyld import slot for that call.

[Boundary.linked](Boundary.antt) runs the extracted words in the A64
model for all four pairs, starting at that caller's `BL`. Every step
checks the PC, including entry to C and both returns. There are 49
steps, including 30 of the 31 adapter instructions. The stack check
skips its overflow branch. The inline stub changes to the host stack.
At C entry X0 and X1 must still hold the arguments, SP must be aligned
at `0x300007ff0` and X30 must point back into the stub. The proof follows
the actual C code and the two frame restorations to the next caller
instruction, checking the restored SP, X29 and the answer in X9.

`Boundary.effect` independently checks the C leaf's two words,
`and w0, w0, w1` and `ret`. For arbitrary remaining state it changes
only X0 and PC, returning conjunction and jumping to X30. In a separate
signed copy the last `BL` targets the real `_declared_eight` instead.
The checker reads the changed word back without running that copy.
`Boundary.refused` proves that this loses the expected C entry PC on the
true, true case. Substituting that word for the original one in the
kernel's contract check must give `TypeMismatch` at `Boundary.trial`.

In the 1 January 2027 run the signed file had SHA256
`e684288a914144fb2bebd53638423082a2a0bd6d3d4e3cbd809f4bd74a155d07`.
The caller at `0x101044a1c` entered the adapter at `0x101044bf0`. The
last branch word `0x97bedacf` reached `_declared_both` at `0x10000534c`.
The control word `0x97bedad1` targeted `0x100005354`. The checker reads
these values anew on every run. The installed `antt-core` accepted
`Boundary.missing`, `effect`, `linked`, `refused` and the positive trial
without axioms. The changed trial failed at the expected type check.

The model has zero slide, flat memory, guest SP `0x200000000`, stack
limit `0x1ff800010`, X29 `0x200001000`, thread key offset 16, frame
`0x300004000` and host stack top `0x300008000`. The rest of the starting
state is arbitrary. Four exact words are outside the decoder, as
`Boundary.missing` checks. Local steps model reading TPIDRRO_EL0 as
`0x300000005`, masking its low three bits, pushing X16 on the host stack
and popping it. These steps, the layout and symbol extraction, instruction
placement, native extensions and toolchain are trusted.

The machine check covers this linked Boolean call only. It excludes
other signatures, noncanonical argument words, alternative providers,
dynamic interposition, callbacks, multiple threads and effects on memory
or the system by the provider. The MIR verdict still assumes the four
C contracts listed above. It trusts the external implementations,
including normal C ABI behavior. This proof connects one site to its
observed code under the stated model. It does not derive the call
state from startup, verify Clang, prove Darwin execution or establish a
theorem about the whole executable.

## Fixed calls through Clang

For more than eight arguments, floats or structs by value, [values.py](values.py) generates an
explicit adapter. The program calls a Rattle wrapper with typed arguments. The wrapper lends the
addresses of its local arguments and result to a C function through one `usize`. Clang compiles
that function's call to the provider with the full Darwin signature. Direct declarations in the
compiler still have the limits above.

Use an input file containing only public `#[repr(C)]` structs and one `unsafe extern "C"` block.
Write each function as `safe fn example(x: f32, y: Pair) -> Pair;` with a fixed, nonempty list of
named parameters. The types can be integers, Booleans, floats or earlier structs. Use a matching
C header with named struct tags. The generated C checks field types, offsets, sizes, alignments
and prototypes against that header. Variadics and the runtime's reserved names are refused.
The generated wrappers are unsafe. Use only a trusted provider that implements its header, returns
valid values and returns normally. No proof covers this path.

For example, build the shared ABI fixture from the repository root with a Mac kit in `KIT`.
Use a fresh `OUT` directory whose path contains no spaces, as `RATTLE_OBJECTS` separates paths
with spaces.

```sh
abi=linux-arm64/c-abi
sed '/safe fn c_slice/,$d' "$abi/shapes.rt" > "$OUT/fixed.rt"
echo '}' >> "$OUT/fixed.rt"
python3 -B macos/declared/values.py "$OUT/fixed.rt" -o "$OUT/src"
cp macos/declared/by_value.rt "$OUT/src/main.rt"
xcrun clang -O2 -Werror -include "$abi/abi.h" -c "$OUT/src/values.c" -o "$OUT/values.o"
xcrun clang -O2 -Werror -c "$abi/callee.c" -o "$OUT/callee.o"
RATTLE_OBJECTS="$OUT/values.o $OUT/callee.o" python3 -B macos/bootstrap/build.py \
    "$KIT" "$OUT/src/main.rt" -o "$OUT/program"
"$OUT/program"
```

[The comparison with Clang](../library/test_abi.py) runs this program and a C host calling
Rattle exports. Use `python3 -B macos/library/test_abi.py --kit "$KIT"` with a kit that has
`rattle-mac staticlib`.

## The adapters' words

```sh
python3 -B macos/declared/words.py PROGRAM...
```

finds in each program the adapter of each declared function, from the branch to its C name, and
compares every word with the listing in [words.py](words.py), written from what the adapter README
says of a call to C: mixed widths and Booleans included. It reports the first word that differs, and
changes one word of each adapter to show it. Of the two branches in an adapter only the instruction is
compared, as their distances are the link's. It is a test, not a proof.

## With a verdict

```sh
python3 -B macos/declared/verdict.py KIT [--cache DIR]
```

`KIT` has the hosted compiler built from this checkout. `rattle verdict --target aarch64-macos --axiom PATH`
checks the program of [assuming](assuming/src/main.rt) with the contracts of its C functions taken as axioms,
prints that the verdict is conditional and names them, and writes the Mac assembly of the same build, which
is linked as usual. The check also tries a false contract, which the verdict takes and the program
disproves when it runs, a body that is wrong under its own contracts and a second thread, and compares
the adapters of this program and the ordinary one.

The verdict says that the program's MIR keeps `main`'s contract if those contracts hold. Without
`--axiom`, a Mac verdict is refused.

A theorem, [`mac_declared_built`](../../rattle/compiler/backend/aarch64/proofs/refinement/declared/README.md),
takes what a successful `--baseline` build ensures of its image to the Mac's turns, under premises that
it names. It isn't about the assembly that the verdict writes, Apple's link or the C side. A dev verdict,
without `--baseline`, builds through `build/specializing` and isn't covered. An ordinary `build` of a
program with C functions isn't covered either: it says "No theorem covers this" of its link. `-O3` is
refused.

## What covers a build

```sh
python3 -B macos/declared/scope.py KIT [--cache DIR]
```

says of the program of [assuming](assuming/src/main.rt) what the compiler's verdict covers and which
declared names it assumes, then shows where that answer isn't given: smaller table space gets another
one; a second thread, a name of the runtime's, `-O3` and `--mir` get no verdict; a function that no object
has gets a verdict and no program ([scope](scope)). A program whose proof fails still builds without one,
and then only the assumed names are said.

Each Mac link with declared C functions also runs a proved
[check](../../rattle/compiler/backend/aarch64/admission/src/binding.rt): each declared function has its
adapter's code, which branches to its C name, the link defines that name, and the adapters of one name
have the same words.

No theorem is about a finished executable. `mac_declared_built`, above, is about the image of a
`--baseline` build.

## What a build admits

[admission](../../rattle/compiler/backend/aarch64/admission/src/lib.rt) has one
function over the declared names, the names used other than by their adapter's call, and the adapters
and branches. Its contract says that when it returns `Ok`, no declared name is `main`, `mmap`, `munmap` or
`pthread_create` or starts with `rat_`, none is used in another way, and each has an adapter and a branch.
`rattle-bazel test //compiler/backend/aarch64/admission:admission_test` proves it. The check also tries a
function pointer, `rat_*`, a missing object and an object that takes a runtime name. Trusted of the
driver: it hands the function the real lists, and it links what the function admitted.

`mmap`, `munmap` and `pthread_create` are the calls that the runtime wraps in barriers. The list isn't
proved complete for other C functions that map memory or start threads.

The general admission check allows one thread and excludes `-O3`. Its contract leaves the build, adapters,
link and C implementations outside the theorem. [The linked Boolean call](#a-linked-boolean-call) has a
separate check for one adapter and one provider. A library can't declare C functions.
