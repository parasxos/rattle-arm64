# The Mac theorem for a Quick build

    bazel test --define=a64_logic=on --define=a64_assembler=on \
        //compiler/backend/aarch64/proofs/refinement/macquick:macquick_test

`specs/Quick.antt` carries the Mac theorem to the objects that a Quick build links for a single-threaded
program. `HasQuickForm` names what it takes of one build: the objects, what the driver ensures of them
(`AreBuiltFast`), the source that the specialized program was made from (`built.specializes`), and what `link`
ensures of the file (`can_link`, `linked`). The lemmas for the Mac turns are the ones for O3.

- `mac_follows_quick`: every finite run of the Mac turns keeps soundness and shows a run. A finite run is
  related to the specialized program; that this one stands in for the source as written is proved for whole
  fair behaviours only.
- `mac_fair_quick`: a fair run does only what the source as written may do. Fairness is a premise, the calls
  that may block are `may_hang`, and neither termination nor the existence of such a run is claimed.
- `mac_witness_quick`: one host, launch and process of the model meet the premises about the launch. It is no
  launch that macOS was seen to make.

## One successful Quick attempt

[`quick::executable`](../../../../build/src/quick.rt) is the same stage that
[`run_stages`](../../../build/src/lib.rt) calls. It takes the crates supplied to the
generator. Its `quick` clause concerns the returned bytes and its `fresh` clause
says the retry list is empty. [`quick_of_success`](specs/BuiltQuick.antt) needs both
clauses and `result ≡ Ok it` for the same result. Given `HoldsForeign` and `IsTame`,
it derives `it.retries ≡ []` and `HasQuickForm` for exactly `it.bytes`.

1. [`Joining.fast_of_code`](../../../../build/specializing/lemmas/Joining.antt)
   applies `items_are_built_fast` to the joined workers' code, identifier checks and
   verdict. [`HasFastForm`](../../../../build/specializing/specs/Internal/Parts.antt)
   keeps the [link](../../../codegen/specs/Internal/Pieces.antt) with
   `AreBuiltFast` for its objects and the equality of file bytes. On AArch64 the
   link includes `IsLinkedBody`. The Linux theorem still follows by `compiled_fast`.
2. [`Fitting.is_built`](../../../../build/specializing/lemmas/Fitting.antt)
   supplies `Fit` for the checked origins and `OwnsData` for this file.
   [`build_with`](../../../../build/specializing/proofs/Answers/Root.antt)
   combines the link and verdict with the equality for `counted`. Its `quick`
   clause and that of `specializing::build` return `BuildsFast` on success.
3. [`quick_of_build`](specs/BuiltQuick.antt) projects the form for a given foreign
   implementation. `quick_of_parts` also remains available for the internal results.

A failed attempt provides no form for another generator's output. The outer
`backend::build` may change generators. It has no Quick clause. This theorem also
does not transfer the claim across earlier MIR passes. The
[linked identity example](../../../../../../../macos/modes/quick/README.md) checks
a real specialization and call separately. Its receipt does not supply an internal
`BuildsFast` witness for the installed compiler.

### Focused interface check

Run from the checkout with the Mac kit.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
join=rattle/compiler/backend/aarch64/proofs/refinement/macquick/check_join.py
"$kit/tools/python3" -IB "$join" --kit "$kit" --kernel
"$kit/tools/python3" -IB "$join" --kit "$kit" --kernel --x86
```

The check takes the shared and Mac proof terms and the success clauses of
`link_beside`, `executable_beside`, `counted`, `build_with` and the Quick stage
from source. It models the return fields used and abstracts uninspected types
and predicates. It takes `items_are_built_fast`, `holds_among_more` and
`fast_build` as parameters. The x86 check stops at the shared driver contract.
The kernel checks this projection only. The full generated obligations and
concrete imports require the source build and the `specializing_test`,
`codegen_test`, `backend_test` and `macquick_test` targets.

Each AArch64 control should give a type error. Use `--plant retry` for a nonempty
retry list, `--plant result` for a different result, or `--plant verdict` for a
return value unrelated to the linked file's bytes. The other controls are `--plant objects`,
`--plant body`, `--plant bytes` and `--plant fit`.

### Generated returns and source dependencies

With the kit's packed standard library proofs, check the returns in two reduced
crates. The second command should fail at `quick-executable` on
`returns-clause-quick`.

```sh
returns=rattle/compiler/backend/aarch64/proofs/refinement/macquick/check_return.py
"$kit/tools/python3" -IB "$returns" --kit "$kit"
"$kit/tools/python3" -IB "$returns" --kit "$kit" --plant
```

This uses the actual `quick::executable` and `specializing::build` bodies and
clauses, the `build_with` signature and clauses, and the answer that derives
its ordinary return from the Quick one. It generates and checks the Rattle
obligations with simplified types, hints and predicates. A checked function
that returns the entry id stands in for the specializer internals.
`--plant` changes the caller to return zero in place of the returned bytes.
The fixture uses the kit's core tactic. It does not check the full worker,
verdict or link proofs.

To check the actual source trees, set `generation` to a completed Mac bootstrap
folder containing `generation.json` and `objects/`. This command takes its
recorded dependency interfaces and builds only the linker, specializer and
both backend roots. It reports comparisons with the generation, which uses
the AArch64 root.

```sh
"$kit/tools/python3" -IB arm64-evidence/quick/driver.py --kit "$kit" --generation "$generation"
```

With the 0.4.2 kit and generation, the specializer and AArch64 backend matched
both interfaces and the baseline object byte for byte. The linker's object
differed after the separate change to `aarch64/link/src/relink.rt`. Both its
interfaces matched. The common backend compiled against the AArch64 dependencies
and matched the two interfaces. Its object differs from the AArch64 twin's.
These are unproved baseline builds. No x86 executable is built.

## The optimizing generator's builds

`specs/BuiltBeside.antt` has `mac_follows_beside`: the same Mac lemma for a build at `-O3`, whatever copies it
made. It takes the `HasCompiledFormBeside` and the stand-in of the program that the MIR optimizer was given,
both of which the source of the compiler's `build` ensures (`HasForm`). Its premises about safety and the host
are of that program. `mac_follows_built_beside` takes them from `HasForm`, and `mac_fair_built_beside` says of
the same build that a whole fair run is a behaviour of that program. `mac_witness_beside` gives one host,
launch and process of the model that meet the premises about the launch together.

## Premises

The finite prefix theorem takes, of the source as written and of one build:

- the source: closed (`IsClosed`), plain (`IsPlain`) and safe (`IsSafe`, a theorem about it, not about the file);
- the host: it suits the source (`IsHost`) and has no vDSO;
- the loader: the process, host and launch are a `MacLaunch` of the file's words, with all that
  [the O3 theorem's README](../macrun_theorem/README.md) assumes of the loader, the writer of the Mac file, the
  operating system and the CPU;
- table space: the tables lead to the instances that `AreBuiltFast` declares (`are_instances`,
  `keeps_declared`), and no more is assumed of the space that holds them;
- statics: no premise of their own, they are what `AreBuiltFast` says the objects hold;
- foreign code: only the `foreign` declarations that `AreBuiltFast` takes. Nothing is claimed of code that
  the file does not hold.

`mac_fair_quick` takes the same, and its run is fair (`FairMacRun`).

## Not claimed

Nothing about a finite run's relation to the source as written. Nothing about the Mac file: what is proved of
it is a separate theorem, `IsMacFile` in `../../../macos/writer`, for that writer's files only.
