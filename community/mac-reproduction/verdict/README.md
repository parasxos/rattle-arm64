# Which compiler did the Linux verdict check?

The [ARM64 Linux record](../../../arm64-evidence/proof-run/README.md#the-version-of-041)
reports a pass for `//compiler/cli/rattle:rattle_verdict_test` at `579d2d49d`
(0.4.1), conditional on the AnTT call contracts. Its subject is the
compiler's MIR. The [Mac generation](../REBUILD.md) at `5682cfff3` (0.4.2)
has `proved: false`. There is no transfer of the Linux verdict to that
generation or to the installed compiler here.

From a checkout with both revisions and the release tag, supply the
second receipt from the [rebuild](../REBUILD.md#build-in-a-separate-directory).

```sh
python3 -IB community/mac-reproduction/verdict/compare.py "$work/out/gen2/generation.json"
```

This reads local Git archives in a temporary directory. It checks the
receipt against [the delivery record](../0.4.2-delivery.json), rebuilds the
ordered [Mac plan](../../../macos/optimizer/capture.py), checks the source
ID, all 35 host inputs and every recorded source digest except the three
generated files. It reads both Linux graphs using
[build_reader](../../../arm64-evidence/build_reader.md). It checks the
ordered dependencies, labels, rule options, file lists and Rattle source
hashes against fixed graph digests and [the reviewed differences](changes.tsv).
A change to either graph requires review even if counts stay equal.
This runs no Bazel query, generator, compiler or proof. It compares
specification and proof file lists on Linux, without evaluating the AnTT
libraries, generated sources or proof terms. The older Bazel comparison
in the reader's notes had fewer crates.

## What differs

* **Linux at both commits.** With `a64_logic=on`, `a64_assembler=on` and
  `a64_quick=on`, the target `//compiler/cli/rattle:rattle` selects 230
  crates. Its binary rule sets `const_eval`, `o3`, `whole_program`,
  `profile.txt`, eight threads, `proof_megabytes = 21500` and
  `axioms = ["antt"]`. The verdict is a separate test, with
  `proves_on_build = False` on the binary. Only `macho_writer` changes in
  the two graph projections. Its `lib.rt` changed and it gained `bytes.rt`,
  `commands.rt`, `elf.rt`, `left.rt`, `read.rt`, `runs.rt` and new proof
  and specification files.
* **Mac gen2 against Linux at 0.4.2.** The bootstrap overlay selects 223
  crates. Four occur only on Mac and eleven only on Linux. Of the 219
  shared names, 45 select different labels and 35 have different direct
  dependencies. The TSV gives each difference. A dash means absent,
  `=` means equal paths relative to `src/` and equal bytes. 208 sets
  match, eight differ and three cannot be compared. Mac records digests
  for `compiler_source`, `logic_hashes` and `table_listings`. The Linux
  reader only identifies their generators.
* **Nine differing files in eight shared crates.** The six theory roots
  in `assembler_theory`, `flat_machine`, `linux`, `runtime_theory`,
  `x64_linking` and `x86_processor` contain no function bodies.
  `codegen` changes ghost imports and contracts in `compare.rt` and
  `linked.rt`. In `assembled`, Mac's `definitions_of` calls
  `x64_assembly::define_all`. The Linux proof twin refuses any nonempty
  list. [The caller](../../../rattle/compiler/cli/rattle/src/proved.rt)
  rejects nonempty assembly on AArch64 before this call, and both bodies
  return `Some` of an empty vector for an empty list. This source
  observation gives no general equivalence of the two builds.

## Which Mac exports have a proof?

The [archived backend run](../../../arm64-evidence/proof-run/run.tsv)
at `78d511692` records passing tests for `admission`, `adapters`,
`mac_adapters` and `hosted`. The comparison checks those rows and that
the four crate directories are unchanged through 0.4.2.

* Successful [admission](../../../rattle/compiler/backend/aarch64/admission/src/lib.rt)
  establishes `admitted` for the supplied lists. Each declared name avoids
  the reserved and taken sets and occurs in the adapted and bound sets.
  [check](../../../rattle/compiler/backend/aarch64/admission/src/binding.rt)
  establishes `checked` on the supplied pairs. Each adapter has nonempty
  code with a relocation to its defined import and adapters of the same
  name agree on bytes. [List extraction](../../../rattle/compiler/backend/aarch64/admission/src/lists.rt)
  and reading branch names from the linked image remain assumptions.
* `mac_adapters::add` and `adapters::add_darwin` are partial under
  `never_panics`. The tests give no functional contract for Darwin
  calling conventions or `hosted::named_stubs`. The CLI's
  `hosted::mac_executable` has an unrestricted effects row.
* The [0.4.2 writer proof](../../../macos/native/README.md#what-is-proved-of-the-written-file)
  promises `IsMacFile` on success of `macho_writer::executable` and
  `accepts`. This relates the modeled loaded segments and syscall stubs
  to the linked image. It excludes the entry, runtime, gate destination,
  signature and actual loader. The archived writer test predates these
  contracts. The CLI's `macos::assembly`, `imports` and `rewrite` have
  no such postcondition.

## Outside the verdict

[Generation](../../../macos/hosted/generations.py) makes per-crate
`--baseline` objects and uses `link --unproved --image` with 149 imports.
It builds the assembly function of `cli/src/macos.rt` with `rustc -O`,
then links its output, a bridge, the shim and gate with the supplied
AnTT archive and LLD.
Its byte checks and signing checks do not apply the writer theorem.
[Packaging](../../../macos/package/dev/host/compile.py) builds a fresh
Rust bridge for `aarch64-apple-darwin` and relinks the same objects.
The recipe requires matching joined, ELF and assembly bytes at this
step. Gen2's `rattle` and the installed
`bin/rattle-host` have different hashes. Seeds, generated inputs, the
AnTT implementation, host tools, SDK, linkage, signature, dyld and the
Darwin runtime all remain outside this comparison's proof claims.
