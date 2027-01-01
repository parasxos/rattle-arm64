# A checked O3 specialization

O3 replaces the call to `same<T>` in [main.rt](main.rt) with a call to
`app::same#a55e4460fcbcbfd2`. The new function takes a byte, has no type
parameters and returns its argument directly. The generic body first
assigns the argument to a local. Both calls return 42.

Run this from the checkout root on Apple Silicon with the 0.4.2 kit and
its matching proof records. It builds and runs two programs. Only the
application gets fresh proofs. Missing logic or core records stop the run.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/modes/optimised/check.py --kit "$kit"
```

[check.py](check.py) uses the kit's checked driver with `-O3 --whole-program`
and no fallback. It compares all the hashes in each build record. Within
each build the two verdicts, one writing MIR and one compiling, must have
identical `Program`, `Quoted-app` and `Quoted-core` AnTT modules.

## What the kernel checks

* `Optimised.files` takes the original verdict's actual `Quoted-app.code`
  and `Quoted-core.code` and the payload bytes of both files. [Pack.antt](Pack.antt)
  encodes the MIR constructors used here. [Relation.antt](Relation.antt)
  requires the quoted crates to be exactly the source model, and the encodings
  of the source and specialized crates to equal every supplied byte. The
  verdict includes the limits, entry ID and empty hints. The transformed
  file is a list of three crates, two empty.
* `Optimised.agrees` requires this file evidence. For any system call
  table it expands `RattleDenotation.Program.enter` on both programs
  linked for AArch64. Each main makes the specified direct call. Each
  callee returns 42 and each main continuation given that result also
  returns 42. The trees expose both frame reservations on each side.
  The two table reservations appear only on the generic side. These are
  equations about MIR trees, with returns following successful reservations.
* The control changes both the source promise and argument to 43 and
  gets its own successful O3 verdict. Keep the original quoted crates
  and verdict bytes, substitute the second transformed file. Its encoding
  checks with 43 and `different_returns` proves that result. The original
  proof fails at `Optimised.agrees`. `Optimised.rejects` also proves the
  negation of the relation by reading the changed argument from the first
  call. Trying to describe the substituted file as passing 42 fails
  earlier at `Optimised.files`. Both failures must be kernel type errors.

[The recorded run](record.json) used `antt-core --kernel new` with nat,
char and string on macOS 27.3. It checked the quoted crates and the new
proofs without axioms. The installed driver's verdict checks the source
theorem. The separate kernel run does not replay all of `Program.theorem`.

## Limits

This covers the one specialized call above. The byte format for this
subset is independently written here. Its correspondence to the compiler's
reader, the extraction of the files and modules, and the compiler reporting
its actual generator input remain trusted. The outer eight checksum bytes
of each file are covered by the recorded SHA256, outside the AnTT relation.

No general pass theorem, accounting for exhaustion of resources, or witness
of `HasForm` or `MayStandIn` follows. The [conditional Mac theorem](../../native/README.md#what-is-reported-about-a-checked-o3-build)
and its premises are unchanged. The two executable exits are observations.
