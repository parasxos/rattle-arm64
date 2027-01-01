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

## Joining the Quick parts

[`quick_of_parts`](specs/BuiltQuick.antt) constructs `HasQuickForm` for one Quick attempt.
Its inputs are the following results inside the compiler.

* The workers supply `Every IsPart`. The join supplies `AreJoined` and the identifier check
  supplies `LacksAll`.
* [`link_with`](../../../codegen/src/linked.rt) supplies [`IsLinkOf`](../../../codegen/specs/Internal/Pieces.antt).
  Its [return proof](../../../codegen/proofs/Answers/Linked.antt) keeps both `CanLink` and
  [`link::link`](../../../link/src/lib.rt)'s `IsLinkedBody` for the same objects and bytes.
* The verdict supplies `Fit` and `OwnsData` for the same origins, locals and holders.
  As in the Linux proof, the foreign code must meet `HoldsForeign` and `IsTame`.

The proof locates each share's direct definitions in the combined program and recovers the
origins of the compiled pieces. It applies `items_are_built_fast` to derive `AreBuiltFast`
and keeps that result with the objects and file. The source here is the crates supplied to
the specializer.

The public build contract still returns too little to call this lemma.
[`Joining.is_linked`](../../../../build/specializing/lemmas/Joining.antt) passes
`AreBuiltFast` to the Linux theorem and drops the link witness.
[`Fitting.is_built`](../../../../build/specializing/lemmas/Fitting.antt) supplies `Fit` and
`OwnsData` internally. To expose the Mac form, the driver would need to carry the resulting
object proof and its link through the verdict for the successful attempt. A request for
Quick or bytes returned by a later generator provide no such evidence.

For a small check of the composition with the Mac kit, run this from the checkout.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
join=rattle/compiler/backend/aarch64/proofs/refinement/macquick/check_join.py
"$kit/tools/python3" -IB "$join" --kit "$kit"
```

The check takes the join proof, record fields and lemma signatures from source. It abstracts
uninspected types and predicates, keeps only the fields used from `StartsListed` and `Beside`,
and takes `items_are_built_fast` and `holds_among_more` as parameters. It checks the proof
against those interfaces. The Bazel test above checks the imports and concrete definitions.
The generated return proof for `link_with` is checked by the AArch64 `codegen_test`.
Adding `--plant objects`, `--plant bytes` or `--plant fit` must give a type error by changing
the object list, the output bytes or the verdict predicates. With `--plant body`, the checker
must reject a link whose body describes an empty object list instead of the linked objects.

## The optimizing generator's builds

`specs/BuiltBeside.antt` has `mac_follows_beside`: the same Mac lemma for a build at `-O3`, whatever copies it
made. It takes the `HasCompiledFormBeside` and the stand-in of the program that the MIR optimizer was given,
both of which the source of the compiler's `build` ensures (`HasForm`). Its premises about safety and the host
are of that program. `mac_follows_built_beside` takes them from `HasForm`, and `mac_fair_built_beside` says of
the same build that a whole fair run is a behaviour of that program.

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
it is a separate theorem, `IsMacFile` in `../../../macos/writer`, for that writer's files only. No driver publishes a
`HasQuickForm` for a successful build.
