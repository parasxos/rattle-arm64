# The AArch64 linker used by Quick

The [link function](../../rattle/compiler/backend/aarch64/link/src/lib.rt)
takes objects and returns either an error or bytes. The two successful
paths use a layout that fits directly, or add branch stubs and lay out
the result again. For the same objects and successful return, its
`succeeds` and `body` clauses supply two fields of
[`HasQuickForm`](../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/specs/Quick.antt).

* `can_link` says the objects after `as_linked` can be linked.
* `linked` says the bytes have
  [`IsLinkedBody`](../../rattle/compiler/backend/aarch64/link/specs/Memory.antt)
  for those objects. The body starts at file offset 4096. With that
  body mapped, the process has the program described by the objects.

The proof of these clauses uses the layout and the result of `write`.
Its [two answers](../../rattle/compiler/backend/aarch64/link/proofs/Answers/Root.antt)
use `stays_small` on one path and `gets_stubs` on the other.

## Run on a Mac

Use a trusted [0.4.2 rebuild](../../community/mac-reproduction/REBUILD.md)
for `out` and the matching kit with packed proofs. Both work directories
must be new. A completed exports run can be reused by setting `prepared`
to its work directory and skipping the first command.

```sh
kit=/opt/homebrew/opt/rattle-arm64/libexec
out=/private/tmp/rattle-0.4.2-rebuild
tmp=$(mktemp -d)
prepared="$tmp/exports"
"$kit/tools/python3" -IB community/mac-reproduction/verdict/exports.py \
    --kit "$kit" --rebuild "$out" --work "$prepared"
"$kit/tools/python3" -IB arm64-evidence/quick/link.py \
    --kit "$kit" --prepared "$prepared" --work "$tmp/link" --control
```

[The driver](link.py) takes the dependencies of
[`//compiler/backend/aarch64/proofs/link:link`](../../rattle/compiler/backend/aarch64/proofs/link/BUILD.bazel)
from the BUILD files with AArch64 logic and assembler enabled. It copies
the prepared logic and the contracts of the seven standard library
crates and nine compiler dependencies into its private directory.
These inputs and the compiler are trusted. A successful run writes
`link.json` in the new work directory.

The driver checks the model lock and runs the repository's [model
generator](../../rattle/compiler/backend/aarch64/model/a64-linux/generate.py).
It applies the module renames and overlays from the AArch64 proof view.
It checks the actual interfaces and contracts of `a64_model`,
`a64_linux_chip`, `a64_linux_user` and `link`. It then requests the link
theorem and typing check. Both steps use the full link crate. There are
no model substitutes or standalone copies of the link function.

## Observed on 1 January 2027

[The record](link-m2.json) is from the 0.4.2 Homebrew compiler on
Apple Silicon. The checkout was `f8aa41356`. The inputs prepared by
the exports run used 0.4.2. The nine compiler dependencies and the
AnTT overlays for the model and link were unchanged. The link crate
here includes the later change to `relink.rt`. Both its interface and
its code generation interface matched the release's second generation.
Those two matches do not establish that the object files are identical.

All four interfaces and contracts passed. The compiler then wrote
`link.theorem` and `link.typing`. The recorded five names have generated
goals in `Rattle-link-crate-needs` and corresponding answers in
`proofs.Answers.Root` or `proofs.Answers.Elf`. All three checked modules
record an empty list of holes and the digest of the installed host.
The check used the logic libraries prepared by the exports run. It
does not reproduce a Bazel invocation.

With `--control` the driver used a private copy of the linker proofs
and removed only the two answers named above. It kept the actual
function and its contracts. A separate trial selected `link` without
rechecking callees. It exited 1 with the two recorded goals and
wrote no theorem. Both require
`IfOk result (IsLinkedBody (as_linked objects.now))`, for
`write.result` at line 94 and `write-2.result` at line 98.

## Scope

This checks the linker's own return clauses against its dependency
contracts. It does not run the whole compiler proof graph, prove every
dependency implementation or check an executable verdict. `link_far`,
patching after edits and the Mac file writer have separate boundaries.

To get the complete form, the [Quick build](../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md)
must establish `AreBuiltFast` for exactly these linked objects. It also
has to tie the successful attempt to those bytes, with no retry.
The next consumer of these clauses on this path is
[`linked-link_with-returns`](../../rattle/compiler/backend/aarch64/codegen/proofs/Answers/Linked.antt).
Checking that crate against its actual imports would need 61 crates
including the library. The specializer needs 179 and the complete Mac
Quick target needs 189 under the same two BUILD settings. The
[concrete Quick replay](../../macos/proofs/quick/README.md) observes the
objects and bytes for two builds. It cannot provide that general proof.
