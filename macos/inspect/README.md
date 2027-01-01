# Inspect a function on Apple Silicon

## From one build to its instructions

Try a trusted standalone file with Node 20 or newer, Apple's command line
tools and a Mac kit containing the new `rattle-trace inspect` command.
With the 0.4.2 Homebrew kit, use `python3.13 -IB macos/inspect/function.py`
from this checkout in place of `rattle-trace inspect`. Put `rattle-mac` on
PATH. Keep standalone files in their own folder so the compiler only sees
that project's proof files.

```sh
rattle-trace inspect hello.rt app::main
rattle-trace inspect app.crates square::square --level baseline --keep saved
rattle-trace inspect app.crates app::main --level quick
rattle-trace inspect app.crates app::main --level o3
```

The [example project](../package/dev/test-example) has two crates.
The helper `square::square` survives baseline compilation. Quick can inline
it, so select its caller `app::main` to see the optimized instructions.
The heading names the requested build level. Read any fallback messages
before attributing a function to a particular generator. Inspection never
runs the program.

### Return to a saved build

```sh
rattle-trace inspect saved/program square::square --source app.crates
rattle-trace inspect saved/program square::square
rattle-trace inspect saved/program.elf square::square
```

The first command matches the hashes of all crate roots, the verdict MIR,
the linker input and the executable against the trusted build record.
The next two show assembly alone, first at the Mac address and then at
the original ELF address. A stale source, missing record or unavailable
MIR also leaves just assembly. The record identifies the crate roots. It
does not authenticate itself, the entire module tree or every build input.

For another existing executable supply `--image FILE` from the same
build's `--keep-image`. Guest labels are absent from the bare Mach-O.
Optionally pass `--source PROJECT`, `--mir FILE` and `--record FILE` for
a matched view. The default companion names append `.elf`, `.mir` and
`.json` to the executable name.

The Mac view compares every selected instruction with the ELF before
disassembling. It refuses missing or ambiguous symbols and system calls
rewritten by the linker. The source view covers simple top-level
`crate::function` declarations. The MIR is the verdict input before
optimization. No theorem connects these views to individual source lines.

### Local check

On 1 January 2027 the staged command on an M2 Max with macOS 27.3 and
the 0.4.2 compiler showed 110, 43 and 137 Mac instructions for
`app::main` from the two-crate example at baseline, Quick and O3.
A standalone copy of [hello.rt](../hello.rt) showed 69 at baseline.
Editing the helper after the build suppressed both source and MIR.
`python3.13 -B macos/inspect/test_function.py` tests the matching rules
with fixtures, without compiling anything.

## Inspect through a rebuilt compiler

Use Apple's command line tools including `llvm-objdump`, a matching checkout
and trusted inputs. By default this experimental tool requires the complete
output of a [native two-pass rebuild](../rebuild/README.md). The smaller
bootstrap package alone lacks the compiler's internal objects. A separate
[one-pass option](#one-native-pass) works with the native Mac seed.

```sh
python3 -B macos/inspect/show.py "$REBUILT_PREFIX" macos/checks/score.rs weighted_score
```

Supply one standalone executable source file in `.rt` or the supported Rust
dialect in `.rs`. The chosen function must have a unique, simple top-level
name and remain present in linked code under that exact name. The scanner
includes outer attributes and Rattle contract clauses, and stops at the
closing brace of the function body. It skips nested functions, methods and
declarations without bodies. It refuses ambiguous names and functions
guarded by `cfg` or `cfg_attr`. It does not expand macros or load additional
modules.

The command verifies the rebuilt compiler and artifacts against their stage
digests. It compiles [reader.rt](reader.rt) against that build's compiler
libraries, omitting the bootstrap main object. This uses the compiler's own
`disk::read_with_limits` decoder and MIR traversal. The reader prints the
selected function's statements in preorder, indented by nesting depth.
These are the statements checked by the front end before optimization.

For the input program the driver emits MIR and one baseline object. It links
the same objects to ELF and to a signed Mac executable. The ELF symbol gives
the selected function's address and size. [validate.py](../validate.py) must
find the same code bytes at that offset in the Mac image. It rejects functions
with rewritten system calls. The driver disassembles exactly that range of
the linked Mac binary and checks the address of every instruction.

The output groups source lines, MIR and instructions by function. It provides
no line-to-instruction mapping or proof of compilation. The command executes
the newly built MIR reader. It does not execute the supplied program.
Artifacts live in a temporary directory for the duration of the command.

## One native pass

To inspect a function or build a [Darwin profile](../darwin/BINDINGS.md)
before a second pass completes, use the `prefix` and `handoff` directories
from [the Mac seed build](../rebuild/SEED.md). Set `OUT` to the seed build
directory and choose a new stage directory outside both inputs.

```sh
export RATTLE_NATIVE_PREFIX="$OUT/prefix"
export RATTLE_HANDOFF="$OUT/handoff"
export RATTLE_SINGLE_STAGE="$OUT/inspection"
python3 -B macos/inspect/single.py "$RATTLE_NATIVE_PREFIX" "$RATTLE_HANDOFF" \
  "$RATTLE_SINGLE_STAGE"
```

Record the printed SHA-256 digest of `report.json` in a trusted location.
Set `RATTLE_STAGE_SHA256` to that value before reusing this build. Never
take the expected digest from an untrusted copy of the report.

```sh
unset RATTLE_REBUILT_PREFIX
export RATTLE_STAGE_SHA256
python3 -B macos/inspect/show.py "$RATTLE_NATIVE_PREFIX" macos/checks/score.rs \
  weighted_score --handoff "$RATTLE_HANDOFF" --single-stage "$RATTLE_SINGLE_STAGE" \
  --stage-sha256 "$RATTLE_STAGE_SHA256"
python3 -B macos/inspect/test_show.py -v
```

The builder uses the same native stage function as the two-pass command.
Its report records the handoff and source manifests, compiler, assembly and
all three outputs per crate. The reader checks the recorded hashes, compiler
signatures and revision headers, and requires all 21 library files to match
the Mac seed and handoff. The compiler and its assembly can change from
the seed. This route verifies one build's integrity and exercises it locally.
It makes no claim of reproducibility across passes, authorship, or proof.
It never creates or accepts a substitute for `comparison.json` in the
default mode.

## Tests

```sh
python3 -B macos/inspect/test_show.py -v
RATTLE_REBUILT_PREFIX="$REBUILT_PREFIX" python3 -B macos/inspect/test_show.py -v
```

With the single-stage variables unset, the first run checks source bounds,
input consistency and disassembly of an independent paired ELF and Mac fixture.
The fixture also needs the LLVM linker described in the [Mac instructions](../README.md).
The second command enables the compiler test. It builds and runs the supplied score example, checks
for the named function and a MIR return statement, and requires rejection of a
missing name and truncated MIR file. Without a real rebuild this test is skipped.
